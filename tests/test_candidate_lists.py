import unittest

from data.candidate_lists import _valid_trade_plan


class ActionableTradePlanTests(unittest.TestCase):
    def setUp(self):
        self.pullback = {
            "pullback_entry_status": "available",
            "pullback_entry_low": 96,
            "pullback_entry_high": 98,
            "pullback_stop_loss": 92,
            "pullback_target_1_zone_low": 106,
            "pullback_target_2_zone_low": 112,
            "pullback_reward_risk_target_1": 2.0,
            "breakout_status": "confirmed_close_required",
        }

    def test_valid_pullback_setup_is_actionable(self):
        self.assertTrue(_valid_trade_plan(self.pullback))

    def test_waiting_for_deeper_pullback_is_not_actionable(self):
        plan = dict(self.pullback, pullback_entry_status="wait_for_deeper_pullback")
        self.assertFalse(_valid_trade_plan(plan))

    def test_breakout_above_resistance_still_needs_retest(self):
        plan = dict(
            self.pullback,
            pullback_entry_status="wait_for_deeper_pullback",
            breakout_status="close_above_resistance_needs_retest",
            breakout_retest_zone_low=99,
            breakout_retest_zone_high=101,
            breakout_stop_loss=95,
            breakout_target_1_zone_low=110,
            breakout_target_2_zone_low=120,
            breakout_reward_risk_target_1=2.0,
        )
        self.assertFalse(_valid_trade_plan(plan))

    def test_confirmed_breakout_retest_is_actionable(self):
        plan = dict(
            self.pullback,
            pullback_entry_status="wait_for_deeper_pullback",
            breakout_status="retest_confirmed",
            breakout_retest_zone_low=99,
            breakout_retest_zone_high=101,
            breakout_stop_loss=95,
            breakout_target_1_zone_low=110,
            breakout_target_2_zone_low=120,
            breakout_reward_risk_target_1=2.0,
        )
        self.assertTrue(_valid_trade_plan(plan))

    def test_invalid_stop_or_low_reward_risk_is_rejected(self):
        bad_stop = dict(self.pullback, pullback_stop_loss=97)
        low_rr = dict(self.pullback, pullback_reward_risk_target_1=1.0)
        self.assertFalse(_valid_trade_plan(bad_stop))
        self.assertFalse(_valid_trade_plan(low_rr))


if __name__ == "__main__":
    unittest.main()
