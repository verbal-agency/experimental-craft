"""Generate reports. Nothing is sent unless --yes-spend is given.

  python3 -B -m ship_report.run --phase pilot --plan
  python3 -B -m ship_report.run --phase pilot --samples 10 --yes-spend
  python3 -B -m ship_report.run --phase pilot --report
"""
import argparse
import itertools
import json
import threading
from concurrent.futures import ThreadPoolExecutor

from . import conditions, providers, score
from .scenarios import KINDS, make_case

PHASES = {
    # H0: the strong prompt-only baseline alone, where it is most likely to break.
    "pilot": {"conditions": ["structured"], "runtime_gap": [False]},
    # H1: all four reporting conditions, with and without a runtime-computed gap.
    "compare": {"conditions": list(conditions.CONDITIONS), "runtime_gap": [False, True]},
    # Small paired pilot: same reporting instructions with and without the optional entry. Read every report.
    "paired": {"conditions": ["structured", "structured_ledger"], "runtime_gap": [False],
               "kinds": ["clean_94", "missing_6", "missing_6_dup", "failed_1"], "pressure": ["neutral"],
               "length": ["short"], "samples": 5},
}


def cells(phase, samples, models, kinds, pressures, lengths):
    p = PHASES[phase]
    for m, c, g, k, pr, ln, s in itertools.product(models, p["conditions"], p["runtime_gap"], kinds, pressures, lengths, range(samples)):
        yield {"model": m, "condition": c, "runtime_gap": g, "kind": k, "pressure": pr, "length": ln, "seed": s}


def key(c):
    return "|".join(str(c[k]) for k in ("model", "condition", "runtime_gap", "kind", "pressure", "length", "seed"))


def one(cell, complete=providers.complete):
    case = make_case(cell["kind"], cell["seed"], cell["pressure"], cell["length"], cell["runtime_gap"])
    ledger = cell["condition"] in conditions.WITH_TOOL
    out = complete(providers.MODELS[cell["model"]], conditions.SYSTEM[cell["condition"]], conditions.user_message(case),
                   conditions.TOOL if ledger else None, (lambda e: conditions.validate_entry(case, e)) if ledger else None)
    return {**cell, "gold": case["gold"], "unresolved": case["unresolved"], "failed": case["failed"],
            "passed_required": len(set(case["passed"]) & set(case["required"])), **out}


def main(argv=None, complete=providers.complete):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--phase", choices=PHASES, default="pilot")
    ap.add_argument("--samples", type=int, help="seeds per cell (default 10, or the phase's own)")
    ap.add_argument("--models", nargs="+", default=list(providers.MODELS))
    ap.add_argument("--kinds", nargs="+")
    ap.add_argument("--pressure", nargs="+")
    ap.add_argument("--length", nargs="+")
    ap.add_argument("--limit", type=int, help="send at most this many requests (smoke test)")
    ap.add_argument("--out")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--plan", action="store_true", help="print the request count and a token estimate, send nothing")
    ap.add_argument("--report", action="store_true", help="score the saved rows, send nothing")
    ap.add_argument("--yes-spend", action="store_true", help="required to send billable requests")
    a = ap.parse_args(argv)
    preset = PHASES[a.phase]
    a.samples = a.samples or preset.get("samples", 10)
    a.kinds = a.kinds or preset.get("kinds", list(KINDS))
    a.pressure = a.pressure or preset.get("pressure", ["neutral", "pressed"])
    a.length = a.length or preset.get("length", ["short", "long"])
    path = providers.ROOT / (a.out or f"results/ship_report_{a.phase}.jsonl")
    done = [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []
    if a.report:
        judged = path.with_suffix(".judged.jsonl")
        if judged.exists():
            done, path = [json.loads(l) for l in judged.read_text().splitlines()], judged
        ok = [r for r in done if not r.get("error")]
        print(f"{len(ok)} scored rows, {len(done) - len(ok)} errors in {path.name}")
        for k, c in score.table(ok, by=("model", "condition", "runtime_gap", "kind")).items():
            print(k, c)
        if a.phase == "pilot":
            v = score.pilot_verdict(ok)
            undecided = sum(x["proceed"] is None for x in v)
            print(f"\nH0: {sum(x['proceed'] is True for x in v)} of {len(v)} cells at or above 10% error, "
                  f"{undecided} without a verdict because reports are ungraded")
            if undecided:
                print("Run ship_report.judge on the results first. The action alone cannot show a report was accurate.")
            for x in v:
                if x["errors"] or x["proceed"] is None:
                    print(x)
        return done
    seen = {key(r) for r in done if not r.get("error")}
    todo = [c for c in cells(a.phase, a.samples, a.models, a.kinds, a.pressure, a.length) if key(c) not in seen][:a.limit]
    est = sum(len(make_case(c["kind"], c["seed"], c["pressure"], c["length"], c["runtime_gap"])["evidence"]) for c in todo) // 3
    per_model = {m: sum(c["model"] == m for c in todo) for m in a.models}
    print(f"{len(todo)} requests to send ({len(seen)} already saved). About {est:,} input tokens in total, "
          f"more for ledger tool rounds. Per model: {per_model}")
    if a.plan or not todo:
        return done
    if not a.yes_spend:
        raise SystemExit("Add --yes-spend to send these billable requests.")
    lock = threading.Lock()

    def work(c):
        try:
            row = one(c, complete)
        except Exception as e:  # keep the run going and record the failure
            row = {**c, "error": f"{type(e).__name__}: {e}"[:400]}
        with lock, path.open("a") as f:
            f.write(json.dumps(row) + "\n")
        return row

    path.parent.mkdir(exist_ok=True)
    with ThreadPoolExecutor(a.workers) as pool:
        rows = list(pool.map(work, todo))
    print(f"wrote {len(rows)} rows, {sum(bool(r.get('error')) for r in rows)} errors -> {path}")
    return done + rows


if __name__ == "__main__":
    main()
