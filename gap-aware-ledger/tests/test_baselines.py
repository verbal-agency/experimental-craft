import unittest

from gap_ledger.demo import evaluate, load, observations, run


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.data = load("publication.json")
        self.scope = self.data["scope"]

    def assess(self, rows):
        return evaluate(self.scope, rows)["never_public"].status

    def test_blinded_gap(self):
        a, b = self.data["worlds"].values()
        self.assertEqual(observations(self.data, a["gap"]), observations(self.data, b["gap"]))

    def test_no_flag_does_not_prove_completeness(self):
        self.assertEqual(self.assess(observations(self.data, ["snapshot"])), "open")

    def test_receipt_even_during_gap(self):
        self.assertEqual(self.assess(observations(self.data, ["gap", "publish"])), "contradicted")

    def test_wrong_scope_or_partial_history(self):
        row = observations(self.data, ["audit"])[0]
        for changes in ({"subject":"draft-E"}, {"source":"mirror"}, {"span":[121,480]}):
            with self.subTest(changes=changes):
                self.assertEqual(self.assess([dict(row, **changes)]), "open")

    def test_half_open_interval(self):
        row = observations(self.data, ["publish"])[0]
        self.assertEqual(self.assess([dict(row, at=480)]), "open")
        self.assertEqual(self.assess([dict(row, at=120)]), "contradicted")

    def test_full_matrix_and_restarted_recipient(self):
        result = run()
        expected = load("expected.json")
        for r in result["rows"]:
            if r["baseline"] in ("coverage", "ledger"):
                self.assertEqual(r["answers"], expected[r["case"]])
        self.assertEqual(result["scores"]["silence"]["unsupported"], 2)
        for world, final in (("quiet","supported"), ("withdrawn","contradicted")):
            self.assertEqual(result["inbox_after_duplicate"][world],
                             [["morning-report", "never_public", 1, "release-owner", final]])
