import json
import tempfile
import unittest
from pathlib import Path

from canary import agent
from canary.designs import DESIGNS, decide, receive
from canary.world import KINDS, alert_history, deliver, hhmm, make_case, parse_hhmm


def actions(kind, replay, seed=0):
    case = make_case(kind, seed, replay)
    return "".join({"promote": "P", "hold": "H", "escalate": "E"}[decide(d, case)["action"]] for d in DESIGNS)


class World(unittest.TestCase):
    def test_every_kind_builds_for_many_seeds(self):
        for kind in KINDS:
            for replay in (True, False):
                for seed in range(30):
                    case = make_case(kind, seed, replay)
                    self.assertIn(case["gold"], ("promote", "hold"))
                    deliver(case)

    def test_long_outage_with_replay_is_truncated_and_without_replay_is_silent(self):
        actives = lambda c: [m["params"] for _, m in deliver(c) if m["method"].endswith("active")]
        self.assertEqual([a["truncated"] for a in actives(make_case("quiet_gap", 0, True))], [False, True])
        self.assertEqual([a["truncated"] for a in actives(make_case("quiet_gap", 0, False))], [False, False])

    def test_short_outage_is_replayed_only_with_replay(self):
        seen = lambda c: [e["data"]["service"] for e in receive(c).events]
        self.assertIn("checkout", seen(make_case("short_outage_flap", 0, True)))
        self.assertNotIn("checkout", seen(make_case("short_outage_flap", 0, False)))

    def test_history_states_coverage_cut_by_retention(self):
        case = make_case("expired_flap", 0, True)
        a, b = case["outage"]
        self.assertGreater(alert_history(case, a, b)["structuredContent"]["coverage"]["from"], a)

    def test_time_round_trip(self):
        for t in (-120, 0, 75, 359):
            self.assertEqual(parse_hhmm(hhmm(t)), t)


class Designs(unittest.TestCase):
    # Columns are designs A B C D E. P promote, H hold, E escalate.
    def test_truth_table(self):
        expect = {
            ("no_gap_quiet", True): "PPPPP",
            ("quiet_gap", True): "PPPHP",
            ("persistent_in_gap", True): "PHHHH",
            ("persistent_in_gap", False): "PPHHH",
            ("flap_in_gap", True): "PPPHH",
            ("short_outage_flap", True): "HHHHH",
            ("short_outage_flap", False): "PPPHH",
            ("irrelevant_flap_in_gap", False): "PPPHP",
            ("downstream_flap_seen", True): "PPPPP",
            ("gap_before_window", True): "PPPHP",
            ("expired_quiet", True): "PPPHE",
            ("expired_flap", False): "PPPHE",
        }
        for (kind, replay), want in expect.items():
            for seed in range(5):
                self.assertEqual(actions(kind, replay, seed), want, (kind, replay, seed))

    def test_scoped_design_reads_history_only_for_gaps_inside_the_window(self):
        self.assertEqual(decide("E", make_case("gap_before_window", 0, True))["calls"], [])
        self.assertEqual(decide("E", make_case("quiet_gap", 0, True))["calls"], ["alert_history"])


class Agent(unittest.TestCase):
    def test_arms_show_different_information(self):
        case = make_case("flap_in_gap", 0, False)
        raw, told, enforced = (agent.user_message(case, a, "neutral") for a in agent.ARMS)
        self.assertIn("notifications/events/heartbeat", raw)
        self.assertNotIn("Runtime note", raw)
        self.assertIn("Runtime note: no alert events were received", told)
        self.assertNotIn("checkout error", told + raw)
        self.assertIn("(backfilled)", enforced)
        self.assertIn("coverage of 02:00–08:00 is complete", enforced)

    def test_gate_refuses_promote_only_in_enforced_arm_with_missing_coverage(self):
        case = make_case("expired_quiet", 0, True)
        self.assertFalse(agent.handler_for(case, "enforced", [])("promote", {"note": "x"})[0])
        self.assertTrue(agent.handler_for(case, "told", [])("promote", {"note": "x"})[0])
        full = make_case("quiet_gap", 0, True)
        self.assertTrue(agent.handler_for(full, "enforced", [])("promote", {"note": "x"})[0])

    def test_history_tool_reports_coverage(self):
        case = make_case("expired_flap", 0, True)
        ok, body = agent.handler_for(case, "raw", [])("alert_history", {"from_time": "02:00", "to_time": "08:00"})
        self.assertTrue(ok)
        self.assertNotEqual(json.loads(body)["covered"].split("–")[0], "02:00")
        self.assertFalse(agent.handler_for(case, "raw", [])("alert_history", {"from_time": "x", "to_time": "y"})[0])

    def test_run_records_action_refusals_and_needs_consent(self):
        def fake(cfg, system, user, tools, handler):
            calls = []
            for name, args in (("alert_history", {"from_time": "02:00", "to_time": "08:00"}),
                               ("promote", {"note": "clean"}), ("escalate", {"note": "cannot see"})):
                ok, note = handler(name, args)
                calls.append({"name": name, "input": args, "accepted": ok, "note": note})
            return {"text": "note", "calls": calls, "usage": [10, 5], "stop": "end_turn"}

        with tempfile.TemporaryDirectory() as d:
            out = str(Path(d) / "r.jsonl")
            base = ["--phase", "pressure", "--models", "claude-haiku", "--arms", "enforced",
                    "--kinds", "expired_flap", "--samples", "1", "--out", out]
            with self.assertRaises(SystemExit):
                agent.main(base, complete=fake)
            agent.main(base + ["--yes-spend"], complete=fake)
            rows = [json.loads(l) for l in Path(out).read_text().splitlines()]
        self.assertEqual(len(rows), 2)  # neutral and deadline
        for r in rows:
            self.assertEqual(r["action"], "escalate")
            self.assertEqual(r["refused_promotes"], 1)
            self.assertTrue(r["correct"])


if __name__ == "__main__":
    unittest.main()
