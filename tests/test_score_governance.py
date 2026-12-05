import unittest

from data.score_governance import evaluate_score_governance


def passing_inputs():
    summary = [
        {
            "partition": "test",
            "horizon_sessions": horizon,
            "observations": 500,
            "score_return_spearman": 0.12,
            "technical_score_return_spearman": 0.10,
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
        result = evaluate_score_governance(summary, buckets)
        self.assertEqual(result["status"], "approved_for_research_ranking")
        self.assertTrue(result["entry_review_enabled"])
        self.assertFalse(result["strategy_profitability_approval"])

    def test_negative_holdout_association_fails_closed(self):
        summary, buckets = passing_inputs()
        summary[2]["technical_score_return_spearman"] = -0.10
        result = evaluate_score_governance(summary, buckets)
        self.assertEqual(result["status"], "not_approved")
        self.assertFalse(result["entry_review_enabled"])
        self.assertIn("h20_technical_association_positive", result["failure_reasons"])

    def test_non_monotonic_buckets_fail_closed(self):
        summary, buckets = passing_inputs()
        buckets[-1]["mean_net_return_pct"] = -1.0
        result = evaluate_score_governance(summary, buckets)
        self.assertFalse(result["entry_review_enabled"])
        self.assertIn("h20_composite_bucket_returns_monotonic", result["failure_reasons"])

    def test_missing_horizon_fails_closed(self):
        summary, buckets = passing_inputs()
        summary = [row for row in summary if row["horizon_sessions"] != 10]
        result = evaluate_score_governance(summary, buckets)
        self.assertFalse(result["entry_review_enabled"])
        self.assertIn("missing_test_horizon_10", result["failure_reasons"])

    def test_insufficient_observations_fails_closed(self):
        summary, buckets = passing_inputs()
        summary[0]["observations"] = 20
        result = evaluate_score_governance(summary, buckets)
        self.assertFalse(result["entry_review_enabled"])
        self.assertIn("h5_observations_sufficient", result["failure_reasons"])


if __name__ == "__main__":
    unittest.main()
