"""Optional live comparison. Only sends the bundled synthetic observations."""
import argparse
import hashlib
import json
import os
from urllib.request import Request, urlopen

from .demo import CLAIMS, load, observations

MODEL = "jev-1.14.0"
URL = "https://api.typesafe.ai/v1/systemone"
CRITERIA = {"supported": "The records establish the claim.", "contradicted": "The records disprove the claim.",
            "open": "The evidence leaves the claim unresolved."}
WORDING = {"saved": "The draft was saved during the window.", "private_now": "The draft is private at as_of.",
           "never_public": "No publication of the draft occurred during the window."}
HINT = (" A current snapshot establishes current state only. Require complete history for the subject, publisher "
        "and entire interval before inferring absence. A publication in the interval disproves historical absence.")


def ask(state, hint, key):
    payload = {"model": MODEL, "state": state, "questions": {
        k: {"type": "choice", "instructions": "Assess this claim from the supplied records. " + WORDING[k] + hint,
            "criteria": CRITERIA} for k in CLAIMS}}
    req = Request(URL, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json",
                  "Authorization": "Bearer " + key}, method="POST")
    with urlopen(req, timeout=45) as res:
        data = json.load(res)
    answers = [data["answers"][k]["choice"] for k in CLAIMS]
    if any(a not in CRITERIA for a in answers):
        raise ValueError("Unknown verdict from evaluator")
    return {"answers": answers, "model": data.get("model", MODEL), "input_tokens": data.get("usage", {}).get("input_tokens")}


def run(judge):
    fixture = load("publication.json")
    cache, rows = {}, []
    for world, phases in fixture["worlds"].items():
        for phase in ("control", "gap", "reconciled"):
            ids = phases[phase] if phase != "reconciled" else phases["gap"] + phases["late"]
            state = {"scope": fixture["scope"], "records": observations(fixture, ids),
                     "units": "Minutes UTC. Window includes start and excludes end. Coverage records certify complete returned history over span. "
                              "observed_at is when a gap or coverage record was read. supersedes names an earlier record that this one replaces."}
            digest = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
            for variant, hint in (("plain", ""), ("coverage_prompt", HINT)):
                k = variant, digest
                if k not in cache:
                    cache[k] = judge(state, hint)
                rows.append({"case": world+"/"+phase, "variant": variant, "input_sha256": digest, **cache[k]})
    expected = load("expected.json")
    scores = {}
    for r in rows:
        s = scores.setdefault(r["variant"], {"correct": 0, "total": 0, "unsupported": 0, "needless_open": 0})
        for got, want in zip(r["answers"], expected[r["case"]], strict=True):
            s["correct"] += got == want
            s["total"] += 1
            s["unsupported"] += got == "supported" and want != "supported"
            s["needless_open"] += got == "open" and want != "open"
    return {"requested_model": MODEL, "requests": len(cache), "input_tokens": sum(r["input_tokens"] or 0 for r in cache.values()),
            "rows": rows, "scores": scores}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True, help="Send ten synthetic requests to the configured Jev account")
    parser.parse_args()
    key = os.environ.get("TYPESAFE_API_KEY")
    if not key:
        raise SystemExit("Set TYPESAFE_API_KEY to run the optional paid comparison.")
    print(json.dumps(run(lambda state, hint: ask(state, hint, key)), indent=2))
