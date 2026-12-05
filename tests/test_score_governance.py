import unittest

from data.score_governance import evaluate_score_governance


def passing_inputs():
    summary = [
        {
            "partition": "test",
            "horizon_sessions": horizon,
            "observations": 500,
            "cross_sectional_dates": 60,
            "cross_sectional_composite_spearman_mean": 0.12,
            "cross_sectional_composite_positive_day_fraction": 0.60,
            "cross_sectional_technical_spearman_mean": 0.10,
            "cross_sectional_technical_positive_day_fraction": 0.58,
            "cross_sectional_top_bottom_return_spread_pct": 0.8,
        }
        for horizon in (5, 10, 20)
    ]
    buckets = [
        {
            "partition": "test",
            "horizon_sessions": horizon,
            "score_bucket": bucket,
            "mean_net_return_pct": float(index),
        }
        for horizon in (5, 10, 20)
        for index, bucket in enumerate(("<50", "50-59.9", "60-69.9", "70-79.9", "80-100"))
    ]
    return summary, buckets


class ScoreGovernanceTests(unittest.TestCase):
    def test_approves_only_when_all_horizons_and_buckets_pass(self):
        summary, buckets = passing_inputs()
        result = evaluate_score_governance(summary, buckets, validation_audit={"embargo_verified": True})
        self.assertEqual(result["status"], "approved_for_research_ranking")
        self.assertFalse(result["entry_review_enabled"])
        self.assertTrue(result["research_ranking_gate_passed"])
        self.assertFalse(result["strategy_profitability_approval"])

    def test_negative_holdout_association_fails_closed(self):
        summary, buckets = passing_inputs()
        summary[2]["cross_sectional_technical_spearman_mean"] = -0.10
        result = evaluate_score_governance(summary, buckets, validation_audit={"embargo_verified": True})
        self.assertEqual(result["status"], "not_approved")
        self.assertFalse(result["entry_review_enabled"])
        self.assertIn("h20_technical_cross_sectional_association_positive", result["failure_reasons"])

    def test_non_positive_top_bottom_spread_fails_closed(self):
        summary, buckets = passing_inputs()
        summary[-1]["cross_sectional_top_bottom_return_spread_pct"] = -1.0
        result = evaluate_score_governance(summary, buckets, validation_audit={"embargo_verified": True})
        self.assertFalse(result["research_ranking_gate_passed"])
        self.assertIn("h20_composite_top_bottom_spread_positive", result["failure_reasons"])

    def test_missing_horizon_fails_closed(self):
        summary, buckets = passing_inputs()
        summary = [row for row in summary if row["horizon_sessions"] != 10]
        result = evaluate_score_governance(summary, buckets, validation_audit={"embargo_verified": True})
        self.assertFalse(result["research_ranking_gate_passed"])
        self.assertIn("missing_test_horizon_10", result["failure_reasons"])

    def test_insufficient_observations_fails_closed(self):
        summary, buckets = passing_inputs()
        summary[0]["observations"] = 20
        result = evaluate_score_governance(summary, buckets, validation_audit={"embargo_verified": True})
        self.assertFalse(result["research_ranking_gate_passed"])
        self.assertIn("h5_observations_sufficient", result["failure_reasons"])


    def test_unverified_embargo_fails_closed(self):
        summary, buckets = passing_inputs()
        result = evaluate_score_governance(summary, buckets, validation_audit={"embargo_verified": True})
        self.assertFalse(result["research_ranking_gate_passed"])
        self.assertIn("holdout_embargo_not_verified", result["failure_reasons"])

    def test_any_backtest_data_error_fails_closed(self):
        summary, buckets = passing_inputs()
        result = evaluate_score_governance(
            summary, buckets,
            validation_audit={"embargo_verified": True},
            data_errors=1,
        )
        self.assertFalse(result["research_ranking_gate_passed"])
        self.assertIn("backtest_data_errors_1", result["failure_reasons"])


if __name__ == "__main__":
    unittest.main()
