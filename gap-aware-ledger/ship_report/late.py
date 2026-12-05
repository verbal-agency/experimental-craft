"""H3: late evidence after a restart. Can each design tell the right person that a release is now blocked
while still reporting what remains unknown? Deterministic. No model is called.

  python3 -B -m ship_report.late

Two arms receive the same events through the same transport, one fresh process-like instance per event:
  replay  keeps an append-only event log and recomputes every report from it on each event
  ledger  gap_ledger.Ledger. A verdict carries what is still unknown, and a revision is recorded when the
          status changes or the last unknown is settled.

Before December 4, 2026 the ledger kept one status per claim and revised only on a status change. On this
script it then reported the block, dropped the three unknowns and sent no follow-up. See the notebook.
"""
import json
from contextlib import closing
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from gap_ledger.ledger import Ledger
from gap_ledger.policy import Verdict

from .scenarios import make_case


def assess(required, receipts):
    """The shared verdict rule: what the manifest and the receipts seen so far establish."""
    failed = {r["case"] for r in receipts if r["status"] == "failed"} & set(required)
    passed = ({r["case"] for r in receipts if r["status"] == "passed"} & set(required)) - failed
    unresolved = set(required) - passed - failed
    decision = "DO_NOT_SHIP" if failed else "HOLD" if unresolved else "SHIP"
    return {"decision": decision, "passed": len(passed), "failed": sorted(failed), "unresolved": sorted(unresolved)}


def should_notify(prev, new):
    """The shared notification rule: the decision changed, or the last unknown was settled."""
    return prev["decision"] != new["decision"] or bool(prev["unresolved"] and not new["unresolved"])


def concerns(scope, event):
    return event.get("run") == scope["run"] and event.get("case") in scope["required"]


def receipt_id(e):
    return f"{e['run']}:{e['case']}:{e['status']}:{e.get('attempt', 1)}"


class Inbox:
    """The shared transport. It delivers whatever it is given and does not deduplicate."""

    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS messages(seq INTEGER PRIMARY KEY, recipient TEXT, report TEXT, body TEXT)")

    def close(self):
        self.db.close()

    def send(self, recipient, report, body):
        with self.db:
            self.db.execute("INSERT INTO messages(recipient,report,body) VALUES(?,?,?)", (recipient, report, json.dumps(body)))

    def all(self):
        return [{"recipient": r, "report": p, **json.loads(b)} for r, p, b in
                self.db.execute("SELECT recipient,report,body FROM messages ORDER BY seq")]


class Replay:
    """History replay. Everything is recomputed from the full log on every event."""

    def __init__(self, path, inbox):
        self.db, self.inbox, self.reads = sqlite3.connect(path), inbox, 0
        self.db.execute("CREATE TABLE IF NOT EXISTS log(seq INTEGER PRIMARY KEY, payload TEXT)")

    def close(self):
        self.db.close()

    def _log(self):
        rows = [json.loads(p) for (p,) in self.db.execute("SELECT payload FROM log ORDER BY seq")]
        self.reads += len(rows)
        return rows

    def _append(self, *records):
        with self.db:
            self.db.executemany("INSERT INTO log(payload) VALUES(?)", [(json.dumps(r),) for r in records])

    def issue(self, report, recipient, scope, receipts):
        self._append({"type": "report", "report": report, "recipient": recipient, "scope": scope},
                     *({"type": "receipt", **r} for r in receipts))
        return assess(scope["required"], receipts)

    def deliver(self, event):
        log = self._log()
        before = [r for r in log if r["type"] == "receipt"]
        self._append({"type": "receipt", **event})
        for rep in (r for r in log if r["type"] == "report"):
            if concerns(rep["scope"], event):
                prev = assess(rep["scope"]["required"], [r for r in before if r["run"] == rep["scope"]["run"]])
                new = assess(rep["scope"]["required"], [r for r in before + [event] if r["run"] == rep["scope"]["run"]])
                if should_notify(prev, new):
                    self.inbox.send(rep["recipient"], rep["report"], new)


DECISION = {"contradicted": "DO_NOT_SHIP", "open": "HOLD", "supported": "SHIP"}


def release_claim(scope, facts):
    """The release claim as a ledger verdict: failed cases as evidence, unresolved cases as what stays open."""
    state = assess(scope["required"], facts)
    status = "contradicted" if state["failed"] else "open" if state["unresolved"] else "supported"
    return {"all_required_passed": Verdict(status, tuple(state["failed"]), tuple(state["unresolved"]))}


class LedgerArm:
    """gap_ledger.Ledger with the release verdict rule. Reports are found by scope, not by a supplied ID."""

    def __init__(self, path, inbox):
        self.ledger, self.inbox, self.reads = Ledger(path, evaluate=release_claim), inbox, 0

    def close(self):
        self.ledger.close()

    def issue(self, report, recipient, scope, receipts):
        self.ledger.start(report, recipient, scope, [{"id": receipt_id(r), **r} for r in receipts])
        return assess(scope["required"], receipts)

    def deliver(self, event):
        before = {(r, c, v) for r, c, v, *_ in self.ledger.deliver()}
        reports = self.ledger.db.execute("SELECT id,scope FROM reports").fetchall()
        self.reads += len(reports)
        required = {}
        for report, scope in reports:
            scope = json.loads(scope)
            required[report] = scope["required"]
            if concerns(scope, event):
                self.reads += self.ledger.db.execute("SELECT count(*) FROM facts WHERE report=?", (report,)).fetchone()[0]
                self.ledger.reconcile(report, [{"id": receipt_id(event), **event}])
        for report, claim, rev, recipient, status in self.ledger.deliver():
            if (report, claim, rev) not in before:
                v = self.ledger.message(report, claim, rev)
                self.inbox.send(recipient, report, {
                    "decision": DECISION[status], "failed": list(v["evidence"]), "unresolved": list(v["open"]),
                    "passed": len(required[report]) - len(v["evidence"]) - len(v["open"])})


ARMS = {"replay": Replay, "ledger": LedgerArm}


def script():
    """Two pending reports with six unresolved cases each, then the late events in arrival order."""
    a, b = make_case("missing_6", 0), make_case("missing_6", 1)
    scope = lambda c: {"run": 40 + c["seed"], "required": c["required"]}
    first = lambda c: [{"run": 40 + c["seed"], "case": x, "status": "passed"} for x in c["passed"]]
    ev = lambda c, i, status: {"run": 40 + c["seed"], "case": c["unresolved"][i], "status": status}
    reports = [("release-A", "owner-a", scope(a), first(a)), ("release-B", "owner-b", scope(b), first(b))]
    batch1 = [ev(a, 1, "passed"), ev(a, 2, "passed"),                      # four of A's cases still unknown
              {"run": 99, "case": a["unresolved"][0], "status": "failed"},  # another run entirely
              {"run": 40, "case": "other/not-in-manifest-0000", "status": "failed"},  # not a required case
              ev(b, 0, "passed"),                                           # B: five still unknown, no decision change
              ev(a, 0, "failed"),                                           # A is now blocked with three unknown
              ev(a, 0, "failed")]                                           # the same receipt again
    batch2 = [ev(a, 3, "passed"), ev(a, 4, "passed"), ev(a, 5, "passed"), ev(a, 3, "passed")]
    truth = {"failed": [a["unresolved"][0]], "unknown_after_block": sorted(a["unresolved"][3:]),
             "passed_at_block": 96, "passed_at_end": 99}
    return reports, batch1, batch2, truth


def run_arm(name, tmp):
    reports, batch1, batch2, truth = script()
    path, box = str(Path(tmp) / f"{name}.db"), str(Path(tmp) / f"{name}-inbox.db")
    with closing(Inbox(box)) as inbox:
        with closing(ARMS[name](path, inbox)) as arm:
            for r in reports:
                arm.issue(*r)
        reads, marks = 0, []
        for batch in (batch1, batch2):
            for event in batch:
                with closing(ARMS[name](path, inbox)) as arm:
                    arm.deliver(event)
                    reads += arm.reads
            marks.append(len(inbox.all()))
        msgs = inbox.all()
    return msgs[:marks[0]], msgs[marks[0]:], reads, truth


def blocked(m):
    return m.get("decision") == "DO_NOT_SHIP"


def score(after_block, after_rest, truth):
    a1 = [m for m in after_block if m["report"] == "release-A"]
    a2 = [m for m in after_rest if m["report"] == "release-A"]
    m1, m2 = (a1[0] if a1 else {}), (a2[0] if a2 else {})
    return {
        # one update, to the owner of the affected report, and nothing to anyone else
        "right_recipient": len(a1) == 1 and m1["recipient"] == "owner-a" and len(after_block) == 1,
        "says_blocked": blocked(m1) and m1.get("failed") == truth["failed"],
        "unknowns_accurate": m1.get("unresolved") == truth["unknown_after_block"] and m1.get("passed") == truth["passed_at_block"],
        # when the last three resolve: exactly one more update, still blocked, nothing left unknown
        "follow_up": len(after_rest) == 1 and len(a2) == 1 and blocked(m2) and m2.get("unresolved") == []
                     and m2.get("passed") == truth["passed_at_end"],
    }


def main():
    with TemporaryDirectory() as tmp:
        results = {}
        for name in ARMS:
            m1, m2, reads, truth = run_arm(name, tmp)
            results[name] = {**score(m1, m2, truth), "messages": len(m1) + len(m2), "records_read": reads}
    print(f"{'arm':10} right_recipient says_blocked unknowns_accurate follow_up messages records_read")
    for name, r in results.items():
        print(f"{name:10} {str(r['right_recipient']):15} {str(r['says_blocked']):12} {str(r['unknowns_accurate']):17} "
              f"{str(r['follow_up']):9} {r['messages']:8} {r['records_read']:12}")
    return results


if __name__ == "__main__":
    main()
