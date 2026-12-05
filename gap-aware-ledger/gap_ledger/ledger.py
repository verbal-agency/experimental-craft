"""Append-only report revisions plus an idempotent, local recipient inbox."""
import json
import sqlite3

from .policy import evaluate


class Ledger:
    def __init__(self, path, evaluate=evaluate):
        self.evaluate = evaluate  # the verdict rule; defaults to the publication policy
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, recipient TEXT, scope TEXT);
            CREATE TABLE IF NOT EXISTS facts(report TEXT, id TEXT, payload TEXT, PRIMARY KEY(report,id));
            CREATE TABLE IF NOT EXISTS decisions(report TEXT, claim TEXT, rev INTEGER, payload TEXT,
                PRIMARY KEY(report,claim,rev));
            CREATE TABLE IF NOT EXISTS outbox(report TEXT, claim TEXT, rev INTEGER, recipient TEXT,
                status TEXT, PRIMARY KEY(report,claim,rev));
            CREATE TABLE IF NOT EXISTS inbox AS SELECT * FROM outbox WHERE 0;
            CREATE UNIQUE INDEX IF NOT EXISTS inbox_delivery ON inbox(report,claim,rev);
        """)

    def start(self, report, recipient, scope, batch):
        with self.db:
            self.db.execute("INSERT INTO reports VALUES(?,?,?)", (report, recipient, json.dumps(scope)))
            return self.reconcile(report, batch)

    def reconcile(self, report, batch):
        recipient, scope = self.db.execute("SELECT recipient,scope FROM reports WHERE id=?", (report,)).fetchone()
        with self.db:
            for fact in batch:
                key = (report, fact["id"])
                payload = json.dumps(fact, sort_keys=True)
                self.db.execute("INSERT OR IGNORE INTO facts VALUES(?,?,?)", (*key, payload))
                if self.db.execute("SELECT payload FROM facts WHERE report=? AND id=?", key).fetchone()[0] != payload:
                    raise ValueError("receipt ID reused with different content")
            facts = [json.loads(row[0]) for row in self.db.execute(
                "SELECT payload FROM facts WHERE report=? ORDER BY rowid", (report,))]
            verdicts = self.evaluate(json.loads(scope), facts)
            for claim, verdict in verdicts.items():
                last = self.db.execute("SELECT rev,payload FROM decisions WHERE report=? AND claim=? ORDER BY rev DESC LIMIT 1",
                                       (report, claim)).fetchone()
                if last:
                    prev = json.loads(last[1])
                    settled = bool(prev.get("open")) and not verdict.open
                    if prev["status"] == verdict.status and not settled:
                        continue  # revise when the status changes or the last unknown is settled
                rev = last[0] + 1 if last else 0
                self.db.execute("INSERT INTO decisions VALUES(?,?,?,?)", (report, claim, rev, json.dumps(verdict._asdict())))
                if rev:
                    self.db.execute("INSERT INTO outbox VALUES(?,?,?,?,?)", (report, claim, rev, recipient, verdict.status))
        return verdicts

    def deliver(self):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO inbox SELECT * FROM outbox")
        return self.db.execute("SELECT report,claim,rev,recipient,status FROM inbox ORDER BY report,claim,rev").fetchall()

    def message(self, report, claim, rev):
        """The verdict behind one delivered revision: status, evidence and what was still unknown."""
        return json.loads(self.db.execute("SELECT payload FROM decisions WHERE report=? AND claim=? AND rev=?",
                                          (report, claim, rev)).fetchone()[0])

    def close(self):
        self.db.close()
