import tempfile
import unittest
from pathlib import Path

from gap_ledger.demo import load, observations
from gap_ledger.ledger import Ledger
from gap_ledger.model_baseline import run as run_model


class RecoveryTests(unittest.TestCase):
    def test_exit_after_reconciliation_before_delivery(self):
        data = load("publication.json")
        phases = data["worlds"]["withdrawn"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.db"
            first = Ledger(path)
            first.start("report-7", "reader-9", data["scope"], observations(data, phases["gap"]))
            first.close()
            second = Ledger(path)
            batch = observations(data, phases["late"])
            second.reconcile("report-7", batch)
            second.close()  # No recipient delivery before this process boundary.
            third = Ledger(path)
            try:
                self.assertEqual(third.deliver(), [("report-7","never_public",1,"reader-9","contradicted")])
                self.assertEqual(third.deliver(), [("report-7","never_public",1,"reader-9","contradicted")])
                with self.assertRaises(ValueError):
                    third.reconcile("report-7", [dict(batch[-1], at=999)])
                self.assertEqual(third.db.execute("SELECT count(*) FROM decisions WHERE claim='never_public'").fetchone()[0], 2)
            finally:
                third.close()

    def test_model_runner_reuses_identical_input_per_variant(self):
        calls = []
        def judge(state, hint):
            self.assertEqual(set(state), {"scope", "records", "units"})
            calls.append(hint)
            return {"answers": ["open"]*3, "input_tokens": 1}
        result = run_model(judge)
        self.assertEqual(len(calls), 10)
        self.assertEqual(result["input_tokens"], 10)
        self.assertEqual(len(result["rows"]), 12)
