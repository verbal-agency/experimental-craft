import unittest

from gap_ledger.mcp import Subscription, from_tool_result, gate
from gap_ledger.mcp_demo import ACTION_NEEDS, SCOPE, active, audit, event, kind_of, naive, run, snapshot, stream
from gap_ledger.policy import evaluate


def heartbeat(cursor="c"):
    return {"method": "notifications/events/heartbeat", "params": {"cursor": cursor}}


class StreamCoverage(unittest.TestCase):
    def test_both_worlds_receive_identical_messages(self):
        self.assertEqual(stream(True), stream(True))
        a, _ = run("quiet")
        b, _ = run("withdrawn")
        self.assertEqual(a.records(kind_of), b.records(kind_of))

    def test_gap_leaves_history_open_and_blocks_the_action(self):
        for world in ("quiet", "withdrawn"):
            _, v = run(world)
            self.assertEqual(v["never_public"].status, "open")
            self.assertEqual(v["saved"].status, "supported")
            self.assertEqual(v["private_now"].status, "supported")
            self.assertEqual(gate(v, ACTION_NEEDS), ["never_public"])

    def test_inferring_from_silence_is_wrong_in_one_world(self):
        self.assertEqual(naive("withdrawn")["never_public"].status, "supported")

    def test_current_snapshot_does_not_cover_history(self):
        v = evaluate(SCOPE, [snapshot()])
        self.assertEqual(v["private_now"].status, "supported")
        self.assertEqual(v["never_public"].status, "open")

    def test_audit_settles_both_worlds(self):
        self.assertEqual(run("quiet", late=True)[1]["never_public"].status, "supported")
        self.assertEqual(run("withdrawn", late=True)[1]["never_public"].status, "contradicted")

    def test_event_type_without_replay_gap_is_recorded_though_server_says_not_truncated(self):
        sub, v = run("quiet", replay=False)
        self.assertEqual(stream(False)[-1][1]["params"]["truncated"], False)
        self.assertEqual([g["span"] for g in sub.gaps], [(125, 485)])
        self.assertEqual(v["never_public"].status, "open")

    def test_unbroken_stream_covers_the_window(self):
        sub = Subscription("draft.changed", "draft-D", "publisher")
        sub.receive(active("c0", False), 119)
        sub.receive(event("e-save", 121, "saved", "c1"), 121)
        for t in range(150, 481, 30):
            sub.receive(heartbeat(), t)
        sub.receive(heartbeat(), 482)
        v = evaluate(SCOPE, sub.records(kind_of) + [snapshot()])
        self.assertEqual(v["never_public"].status, "supported")

    def test_silent_stream_covers_only_up_to_the_last_message(self):
        sub = Subscription("draft.changed", "draft-D", "publisher")
        sub.receive(active("c0", False), 119)
        sub.receive(heartbeat(), 300)  # then nothing: a dead stream looks the same as a quiet one
        self.assertEqual(sub.covered(), [(119, 300)])
        self.assertEqual(evaluate(SCOPE, sub.records(kind_of))["never_public"].status, "open")

    def test_reconnect_with_replay_and_no_truncation_keeps_coverage(self):
        sub = Subscription("draft.changed", "draft-D", "publisher")
        sub.receive(active("c0", False), 119)
        sub.receive(heartbeat("c1"), 200)
        sub.receive(active("c1", False), 300)
        sub.receive(heartbeat("c2"), 481)
        self.assertEqual(sub.gaps, [])
        self.assertEqual(sub.covered(), [(119, 481)])

    def test_webhook_gap_envelope(self):
        sub = Subscription("draft.changed", "draft-D", "publisher")
        sub.receive(active("c0", False), 119)
        sub.receive(heartbeat(), 200)
        sub.receive({"type": "gap", "cursor": "c5"}, 260)
        self.assertEqual(sub.gaps[0]["span"], (200, 260))

    def test_gap_for_another_subject_does_not_open_this_claim(self):
        other = Subscription("draft.changed", "draft-E", "publisher")
        other.receive(active("c0", False), 119)
        other.receive(active("c9", True), 485)
        mine = Subscription("draft.changed", "draft-D", "publisher")
        mine.receive(active("c0", False), 119)
        mine.receive(heartbeat(), 481)
        v = evaluate(SCOPE, other.records(kind_of) + mine.records(kind_of))
        self.assertEqual(v["never_public"].status, "supported")

    def test_describe_names_subject_window_and_reason(self):
        sub, _ = run("quiet")
        [line] = sub.describe(SCOPE["window"])
        self.assertIn("draft-D", line)
        self.assertIn("125 to 485", line)
        self.assertIn("truncated", line)


class PollCoverage(unittest.TestCase):
    def test_partial_batch_covers_only_to_its_last_event(self):
        sub = Subscription("draft.changed", "draft-D", "publisher")
        sub.poll({"events": [], "cursor": "c0", "truncated": False, "hasMore": False}, 119)
        batch = [{"eventId": "e1", "timestamp": 130, "data": {"change": "saved"}}]
        sub.poll({"events": batch, "cursor": "c1", "truncated": False, "hasMore": True}, 485)
        self.assertEqual(sub.through, 130)

    def test_first_truncation_survives_without_a_later_event(self):
        for mode in ("push", "poll", "webhook"):
            with self.subTest(mode=mode):
                sub = Subscription("draft.changed", "draft-D", "publisher")
                if mode == "push":
                    sub.receive(active("fresh", True), 485)
                elif mode == "poll":
                    sub.poll({"events": [], "cursor": "fresh", "truncated": True, "hasMore": False}, 485)
                else:
                    sub.receive({"type": "gap", "cursor": "fresh"}, 485)
                self.assertEqual(sub.gaps[0]["span"], (None, 485))
                self.assertEqual(sub.covered(), [])
                self.assertEqual(sub.gaps_in((125, 480)), [(125, 480)])
                self.assertEqual(sub.gaps_in((490, 510)), [])
                self.assertIn("unknown start", sub.describe((125, 480))[0])
                verdict = evaluate(SCOPE, sub.records(kind_of))["never_public"]
                self.assertEqual(verdict.status, "open")
                self.assertTrue(verdict.evidence)

    def test_wire_poll_keeps_event_time_separate_from_receipt_time(self):
        sub = Subscription("draft.changed", "draft-D", "publisher")
        sub.poll({"events": [], "cursor": "c0"}, "1970-01-01T00:02:00Z")
        e = {"eventId": "saved", "timestamp": "1970-01-01T01:02:10+01:00",
             "name": "draft.changed", "data": {"change": "saved"}}
        sub.poll({"events": [e], "cursor": "c1", "hasMore": True}, 480)
        self.assertEqual(sub.covered(), [(120, 130)])
        self.assertEqual(sub.events[-1]["timestamp"], 130)
        sub.poll({"events": [], "cursor": "c2", "hasMore": False}, 481)
        self.assertEqual(sub.covered(), [(120, 481)])
        self.assertIsInstance(e["timestamp"], str)

    def test_truncated_poll_records_gap(self):
        sub = Subscription("draft.changed", "draft-D", "publisher")
        sub.poll({"events": [], "cursor": "c0", "truncated": False, "hasMore": False}, 119)
        sub.poll({"events": [], "cursor": "c9", "truncated": True, "hasMore": False}, 485)
        self.assertEqual(sub.gaps[0]["span"], (119, 485))


class ToolResults(unittest.TestCase):
    def test_tool_history_and_push_use_the_same_utc_time(self):
        sub = Subscription("draft.changed", "draft-D", "publisher")
        sub.receive(active("c0", False), 120)
        e = event("e1", "1970-01-01T00:02:10Z", "saved", "c1")
        sub.receive(e, 140)
        self.assertEqual(sub.through, 140)
        self.assertEqual(sub.events[0]["timestamp"], 130)
        result = {"structuredContent": {"items": [e["params"]], "coverage": {
            "from": "1970-01-01T00:02:00Z", "to": "1970-01-01T00:02:20Z"}}}
        item, coverage = from_tool_result(result, "draft-D", "publisher", kind_of)
        self.assertEqual(item["at"], 130)
        self.assertEqual(coverage["span"], [120, 140])

    def test_coverage_needs_last_page_and_no_error(self):
        body = audit("quiet")
        self.assertTrue(any(r["kind"] == "coverage" for r in from_tool_result(body, "draft-D", "publisher", kind_of)))
        paged = {**body, "structuredContent": {**body["structuredContent"], "nextCursor": "p2"}}
        failed = {**body, "isError": True}
        bare = {"resultType": "complete", "structuredContent": {"items": []}}
        for r in (paged, failed, bare):
            self.assertFalse(any(x["kind"] == "coverage" for x in from_tool_result(r, "draft-D", "publisher", kind_of)))


if __name__ == "__main__":
    unittest.main()
