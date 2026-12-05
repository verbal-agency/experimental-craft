"""Three structured claims over a half-open interval in one publisher's history."""
from typing import NamedTuple


class Verdict(NamedTuple):
    status: str
    evidence: tuple = ()
    open: tuple = ()  # what this claim still leaves unknown, whatever its status


def evaluate(scope, records, *, require_coverage=True):
    lo, hi = scope["window"]
    facts = [r for r in records if (r["subject"], r["source"]) == (scope["subject"], scope["source"])]
    saved = next((r for r in facts if r["kind"] == "saved" and lo <= r["at"] < hi), None)
    snapshot = next((r for r in facts if r["kind"] == "state" and r["at"] == scope["as_of"]), None)
    publication = next((r for r in facts if r["kind"] == "published" and lo <= r["at"] < hi), None)
    coverage = next((r for r in facts if r["kind"] == "coverage" and r["span"][0] <= lo and r["span"][1] >= hi), None)
    if publication:
        history = Verdict("contradicted", (publication["id"],))
    elif coverage:
        history = Verdict("supported", (coverage["id"],))
    elif require_coverage:
        history = Verdict("open", tuple(r["id"] for r in facts if r["kind"] == "gap"))
    else:
        history = Verdict("supported")
    return {
        "saved": Verdict("supported", (saved["id"],)) if saved else Verdict("open"),
        "private_now": Verdict("supported" if snapshot["value"] == "private" else "contradicted",
                               (snapshot["id"],)) if snapshot else Verdict("open"),
        "never_public": history,
    }
