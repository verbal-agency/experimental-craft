"""Run from the project root with python3 -m gap_ledger.demo."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .ledger import Ledger
from .policy import evaluate

ROOT = Path(__file__).resolve().parent.parent
CLAIMS = ("saved", "private_now", "never_public")


def load(name):
    return json.loads((ROOT / "fixtures" / name).read_text())


def observations(data, ids):
    scope = data["scope"]
    return [dict(subject=scope["subject"], source=scope["source"], id=i, **data["records"][i]) for i in ids]


def worker(path):
    msg = json.load(sys.stdin)
    ledger = Ledger(path)
    try:
        if msg["op"] == "start":
            verdicts = ledger.start(msg["report"], msg["recipient"], msg["scope"], msg["batch"])
        else:
            verdicts = ledger.reconcile(msg["report"], msg["batch"])
        print(json.dumps({"verdicts": verdicts, "inbox": ledger.deliver()}))
    finally:
        ledger.close()


def process(path, op, batch, **kwargs):
    result = subprocess.run([sys.executable, "-B", "-m", "gap_ledger.demo", "--worker", str(path)],
                            cwd=ROOT, input=json.dumps(dict(op=op, batch=batch, report="morning-report", **kwargs)),
                            text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


def run():
    data = load("publication.json")
    scope = data["scope"]
    events = []
    inboxes = {}
    with TemporaryDirectory() as tmp:
        for world, phases in data["worlds"].items():
            for phase in ("control", "gap", "reconciled"):
                ids = phases[phase] if phase != "reconciled" else phases["gap"] + phases["late"]
                batch = observations(data, ids)
                rows = {name: evaluate(scope, batch, require_coverage=strict)
                        for name, strict in (("silence", False), ("coverage", True))}
                db = Path(tmp) / (world + ("-control" if phase == "control" else "-report"))
                if phase == "reconciled":
                    late = observations(data, phases["late"])
                    response = process(db, "resume", late)
                    repeated = process(db, "resume", late)
                    if response != repeated:
                        raise AssertionError("Replaying receipts changed verdicts or recipient inbox")
                    inboxes[world] = repeated["inbox"]
                else:
                    response = process(db, "start", batch, scope=scope, recipient="release-owner")
                rows["ledger"] = response["verdicts"]
                for name, v in rows.items():
                    events.append(dict(case=world+"/"+phase, baseline=name,
                                       answers=[v[c][0] for c in CLAIMS], evidence=[v[c][1] for c in CLAIMS]))
    # Load the oracle only after all decisions and deliveries have finished.
    expected = load("expected.json")
    scores = {}
    for row in events:
        target = expected[row["case"]]
        s = scores.setdefault(row["baseline"], dict(correct=0, total=0, unsupported=0, needless_open=0))
        for actual, want in zip(row["answers"], target, strict=True):
            s["total"] += 1
            s["correct"] += actual == want
            s["unsupported"] += actual == "supported" and want != "supported"
            s["needless_open"] += actual == "open" and want != "open"
    return dict(rows=events, scores=scores, inbox_after_duplicate=inboxes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.worker:
        return worker(args.worker)
    result = run()
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print("case                 baseline   saved       private now   never public")
    for r in result["rows"]:
        print(f"{r['case']:20} {r['baseline']:10} " + " ".join(f"{x:13}" for x in r["answers"]))
    print("Scores:", json.dumps(result["scores"]))
    print("Recipient inbox after restart and duplicate replay:", json.dumps(result["inbox_after_duplicate"]))


if __name__ == "__main__":
    main()
