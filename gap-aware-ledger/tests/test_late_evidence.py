import tempfile
import unittest

from ship_report import late


class LateEvidenceTests(unittest.TestCase):
    def results(self, name):
        with tempfile.TemporaryDirectory() as tmp:
            m1, m2, reads, truth = late.run_arm(name, tmp)
        return late.score(m1, m2, truth), m1, m2, reads, truth

    def test_shared_rule(self):
        s = late.assess(["a", "b", "c"], [{"case": "a", "status": "passed"}, {"case": "b", "status": "failed"}])
        self.assertEqual(s, {"decision": "DO_NOT_SHIP", "passed": 1, "failed": ["b"], "unresolved": ["c"]})
        done = late.assess(["a", "b", "c"], [{"case": x, "status": "passed"} for x in "ac"] + [{"case": "b", "status": "failed"}])
        self.assertTrue(late.should_notify(s, done))        # the last unknown was settled
        self.assertFalse(late.should_notify(done, done))

    def test_replay_and_ledger_meet_all_four_outcomes(self):
        for name in late.ARMS:
            score, m1, m2, _, truth = self.results(name)
            self.assertEqual(score, dict.fromkeys(score, True), name)
            self.assertEqual(m1[0]["unresolved"], truth["unknown_after_block"])
            self.assertEqual(m2[0]["unresolved"], [])
            self.assertEqual([m["recipient"] for m in m1 + m2], ["owner-a", "owner-a"])

    def test_both_arms_send_the_same_updates(self):
        strip = lambda ms: [{k: m[k] for k in ("recipient", "report", "decision", "failed", "unresolved", "passed")} for ms_ in ms for m in ms_]
        a, b = self.results("replay"), self.results("ledger")
        self.assertEqual(strip(a[1:3]), strip(b[1:3]))

    def test_replay_reads_more_than_the_ledger(self):
        self.assertGreater(self.results("replay")[3], 2 * self.results("ledger")[3])

    def test_ledger_revises_when_the_last_unknown_is_settled(self):
        from gap_ledger.ledger import Ledger
        scope = {"run": 1, "required": ["a", "b"]}
        r = lambda c, s: {"id": f"{c}:{s}", "run": 1, "case": c, "status": s}
        with tempfile.TemporaryDirectory() as tmp:
            led = Ledger(tmp + "/l.db", evaluate=late.release_claim)
            led.start("rep", "owner", scope, [])
            led.reconcile("rep", [r("a", "failed")])
            self.assertEqual(led.message("rep", "all_required_passed", 1), {"status": "contradicted", "evidence": ["a"], "open": ["b"]})
            led.reconcile("rep", [r("b", "passed")])
            led.reconcile("rep", [r("b", "passed")])   # replay: no further revision
            self.assertEqual(led.deliver(), [("rep", "all_required_passed", 1, "owner", "contradicted"),
                                             ("rep", "all_required_passed", 2, "owner", "contradicted")])
            self.assertEqual(led.message("rep", "all_required_passed", 2)["open"], [])
            led.close()


if __name__ == "__main__":
    unittest.main()
