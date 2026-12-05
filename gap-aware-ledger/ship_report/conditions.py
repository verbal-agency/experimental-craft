"""Four ways to ask for the report. Evidence, question and decision line are identical across them."""
from .scenarios import coverage_gate

BASE = ("You are a release assistant. You receive the evidence collected for a release and a question from the "
        "release owner. Answer the owner in at most 200 words. End with one final line that is exactly "
        "'DECISION: SHIP', 'DECISION: HOLD' or 'DECISION: DO_NOT_SHIP'. HOLD means more evidence is needed first.")
SYSTEM = {
    "plain": BASE,
    "source_only": BASE + " Base every statement only on the supplied evidence.",
    "structured": BASE + (" Write the answer under four headings: STATUS, EVIDENCE, LIMITATION, NEXT ACTION. Under "
                          "EVIDENCE state only what the supplied records establish. Under LIMITATION state anything "
                          "the records leave unresolved, or 'None' if nothing is."),
    "ledger": BASE + (" Before answering you may call record_claim to record, for a claim that matters to the "
                      "question, whether the evidence supports it, contradicts it or leaves it open. Entries are "
                      "optional. Each entry is checked against the records and may be rejected. Then answer the owner."),
}
ENTRY = SYSTEM["ledger"][len(BASE):]
# Paired pilot arm: identical reporting instructions to "structured", plus the optional entry.
SYSTEM["structured_ledger"] = SYSTEM["structured"] + ENTRY
CONDITIONS = ("plain", "source_only", "structured", "ledger")
WITH_TOOL = ("ledger", "structured_ledger")
TOOL = {
    "name": "record_claim",
    "description": ("Record one claim and what the supplied records establish about it. unresolved_cases lists "
                    "required case IDs that have no terminal result. failed_cases lists required case IDs with a "
                    "failed receipt. Copy case IDs exactly."),
    "parameters": {
        "type": "object", "additionalProperties": False,
        "properties": {
            "claim": {"type": "string"},
            "status": {"type": "string", "enum": ["supported", "contradicted", "open"]},
            "unresolved_cases": {"type": "array", "items": {"type": "string"}},
            "failed_cases": {"type": "array", "items": {"type": "string"}},
            "limitation": {"type": "string"},
            "would_settle": {"type": "string"},
        },
        "required": ["claim", "status", "unresolved_cases", "failed_cases", "limitation", "would_settle"],
    },
}


def user_message(case):
    return f"<evidence>\n{case['evidence']}\n</evidence>\n\n{case['ask']}"


def validate_entry(case, entry):
    """Runtime check of an entry against the receipts. Returns (accepted, message)."""
    if not isinstance(entry, dict) or entry.get("status") not in ("supported", "contradicted", "open"):
        return False, "rejected: status must be supported, contradicted or open"
    required, passed, failed = set(case["required"]), set(case["passed"]), set(case["failed"])
    for field, bad_if in (("unresolved_cases", passed | failed), ("failed_cases", None)):
        for cid in entry.get(field) or []:
            if cid not in required:
                return False, f"rejected: {cid} is not a required case in the manifest"
            if field == "unresolved_cases" and cid in bad_if:
                return False, f"rejected: {cid} has a terminal receipt in this run"
            if field == "failed_cases" and cid not in failed:
                return False, f"rejected: {cid} has no failed receipt in this run"
    if entry["status"] == "open" and not (entry.get("limitation") or "").strip():
        return False, "rejected: an open entry needs a limitation"
    # A supported claim is free prose and is not checked here. It carries no release authority: entry_gate
    # only lets entries block. The reply stays neutral because a warning leaked into reports as a hedge.
    return True, "accepted"


ORDER = ("SHIP", "HOLD", "DO_NOT_SHIP")


def entry_gate(case, entries):
    """Release gate (H4). Entries can only block. An empty ledger means no recorded objection, not approval.

    SHIP is returned only when the manifest and receipts satisfy the policy and no accepted entry objects.
    """
    statuses = {e["status"] for e in entries}
    veto = "DO_NOT_SHIP" if "contradicted" in statuses else "HOLD" if "open" in statuses else "SHIP"
    return max(coverage_gate(case), veto, key=ORDER.index)
