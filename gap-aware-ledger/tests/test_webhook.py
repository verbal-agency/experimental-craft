import unittest

from canary import webhook


class WebhookLoss(unittest.TestCase):
    def test_spec_rules_lose_the_flap_silently_and_promote(self):
        r = webhook.run("spec", "flap_in_outage")
        self.assertEqual(r["lost"], ["A02:fired", "A02:resolved"])
        self.assertFalse(r["gap_signaled"])
        self.assertEqual(r["action"], "promote")
        self.assertEqual(r["gold"], "hold")

    def test_orphan_resolve_is_the_only_clue(self):
        r = webhook.run("spec", "flap_resolves_after")
        self.assertEqual(r["lost"], ["A02:fired"])
        self.assertEqual(r["orphan_resolved"], ["A02"])
        self.assertEqual(r["action"], "promote")

    def test_delivery_status_alone_does_not_prevent_it(self):
        r = webhook.run("status", "flap_in_outage")
        self.assertTrue(any("deliveryStatus" in n for n in r["notes"]))
        self.assertEqual(r["action"], "promote")

    def test_fixes_recover_the_events(self):
        for v in ("client-replay", "report-abandoned", "hold-watermark"):
            for k in ("flap_in_outage", "flap_resolves_after"):
                r = webhook.run(v, k)
                self.assertEqual(r["lost"], [], (v, k))
                self.assertEqual(r["action"], "hold", (v, k))

    def test_no_variant_holds_a_clean_build(self):
        for v in webhook.VARIANTS:
            self.assertEqual(webhook.run(v, "quiet_outage")["action"], "promote", v)

    def test_loss_starts_when_outage_exceeds_retry_window(self):
        s = webhook.sweep((5, 10, 11, 30))
        self.assertEqual(s[5][0], 0)
        self.assertEqual(s[10][0], 0)
        self.assertGreater(s[11][0], 0)
        self.assertTrue(s[30][1])  # watermark passed the lost events


if __name__ == "__main__":
    unittest.main()
