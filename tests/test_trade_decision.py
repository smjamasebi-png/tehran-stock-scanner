import unittest

from data.trade_decision import build_entry_decision


class TradeDecisionTests(unittest.TestCase):
    def plan(self):
        return {
            "pullback_entry_status": "available",
            "pullback_entry_low": 95,
            "pullback_entry_high": 98,
            "breakout_status": "close_above_resistance_needs_retest",
            "breakout_trigger": 105,
            "breakout_retest_zone_low": 102,
            "breakout_retest_zone_high": 106,
            "breakout_stop_loss": 99,
        }

    def good_item(self):
        return {
            "history_quality_status": "verified",
            "volume_audit_status": "verified",
            "live_quote_status": "valid",
            "score": 82,
            "signal_quality_score": 88,
        }

    def test_high_score_does_not_create_buy_now(self):
        decision = build_entry_decision(self.good_item(), self.plan())
        self.assertFalse(decision["buy_now"])
        self.assertEqual(decision["overall_status"], "wait_for_entry_confirmation")
        self.assertEqual(decision["pullback"]["status"], "wait_for_pullback_confirmation")
        self.assertEqual(decision["breakout"]["status"], "wait_for_breakout_retest")

    def test_unverified_volume_blocks_both_scenarios(self):
        item = self.good_item()
        item["volume_audit_status"] = "not_audited_volume_rule_excluded"
        decision = build_entry_decision(item, self.plan())
        self.assertFalse(decision["buy_now"])
        self.assertEqual(decision["overall_status"], "blocked_pending_data_validation")
        self.assertIn("trade_volume_not_verified", decision["pullback"]["reasons"])
        self.assertFalse(decision["breakout"]["eligible_for_entry_review"])

    def test_missing_live_quote_blocks_entry(self):
        item = self.good_item()
        item["live_quote_status"] = "unavailable"
        decision = build_entry_decision(item, self.plan())
        self.assertFalse(decision["pullback"]["eligible_for_entry_review"])
        self.assertIn("live_quote_not_valid", decision["breakout"]["reasons"])

    def test_deeper_pullback_waits_instead_of_fabricating_entry(self):
        plan = self.plan()
        plan.update({
            "pullback_entry_status": "wait_for_deeper_pullback",
            "pullback_entry_low": None,
            "pullback_entry_high": None,
        })
        decision = build_entry_decision(self.good_item(), plan)
        self.assertEqual(decision["pullback"]["status"], "wait_for_deeper_pullback")
        self.assertIsNone(decision["pullback"].get("entry_zone_low"))

    def test_missing_plan_is_blocked(self):
        decision = build_entry_decision(self.good_item(), None)
        self.assertEqual(decision["overall_status"], "blocked_no_trade_plan")
        self.assertFalse(decision["buy_now"])


if __name__ == '__main__':
    unittest.main()