import unittest
import pandas as pd

from data.winner_feature_research import (
    technical_feature_columns,
    summarize_winner_feature_associations,
)


class WinnerFeatureResearchTests(unittest.TestCase):
    def test_feature_columns_are_flattened_and_nonfinite_values_omitted(self):
        result = technical_feature_columns({
            "components": {"trend": 0.8, "momentum": 0.6, "missing": None, "bad": float("nan")}
        })
        self.assertEqual(result, {"feature_trend": 0.8, "feature_momentum": 0.6})

    def test_uses_only_holdout_and_compares_same_date_feature_quintiles(self):
        rows = []
        for day in range(1, 13):
            for rank in range(10):
                rows.append({
                    "signal_date": 20260000 + day,
                    "horizon_sessions": 5,
                    "net_return_pct": float(rank),
                    "symbol": f"S{rank:02d}",
                    "feature_trend": float(rank),
                    "feature_momentum": float(9-rank),
                })
        # A spectacular training-period row must not leak into the test report.
        rows.append({
            "signal_date": 20250001, "horizon_sessions": 5,
            "net_return_pct": 9999, "symbol": "LEAK",
            "feature_trend": 9999, "feature_momentum": 9999,
        })
        result = summarize_winner_feature_associations(
            pd.DataFrame(rows), test_start_signal_date=20260001,
            min_observations=30, min_cross_sectional_dates=10,
        )
        self.assertEqual(result["status"], "completed_descriptive_only")
        trend = next(row for row in result["rows"] if row["feature"] == "trend")
        momentum = next(row for row in result["rows"] if row["feature"] == "momentum")
        self.assertGreater(trend["mean_top_minus_bottom_feature_quintile_return_pct"], 0)
        self.assertLess(momentum["mean_top_minus_bottom_feature_quintile_return_pct"], 0)
        self.assertGreater(trend["mean_winner_minus_loser_feature_value"], 0)
        self.assertLess(momentum["mean_winner_minus_loser_feature_value"], 0)
        self.assertEqual(result["audit"]["input_test_rows"], 120)
        self.assertFalse(result["audit"]["live_score_affected"])
        self.assertFalse(result["audit"]["weight_fitting_performed"])


    def test_cross_sections_smaller_than_ten_symbols_are_excluded(self):
        rows = []
        for day in range(1, 13):
            for rank in range(5):
                rows.append({
                    "signal_date": 20260000 + day,
                    "horizon_sessions": 5,
                    "net_return_pct": float(rank),
                    "symbol": f"S{rank:02d}",
                    "feature_trend": float(rank),
                })
        result = summarize_winner_feature_associations(
            pd.DataFrame(rows), test_start_signal_date=20260001,
            min_observations=30, min_cross_sectional_dates=10,
        )
        self.assertEqual(result["status"], "insufficient_sample")
        self.assertEqual(result["rows"][0]["cross_sectional_dates"], 0)

    def test_universe_description_is_explicit_in_audit_and_limitations(self):
        frame = pd.DataFrame([
            {
                "signal_date": 20260001 + day,
                "horizon_sessions": 5,
                "net_return_pct": float(rank),
                "symbol": f"S{rank:02d}",
                "feature_trend": float(rank),
            }
            for day in range(1, 3)
            for rank in range(10)
        ])
        result = summarize_winner_feature_associations(
            frame,
            test_start_signal_date=20260001,
            min_observations=1,
            min_cross_sectional_dates=1,
            universe_description="all current regular common stocks; ready-score rows only",
        )
        self.assertEqual(
            result["audit"]["universe_description"],
            "all current regular common stocks; ready-score rows only",
        )
        self.assertTrue(any(
            "all current regular common stocks" in item
            for item in result["audit"]["limitations"]
        ))

    def test_missing_test_boundary_fails_closed(self):
        result = summarize_winner_feature_associations(
            pd.DataFrame([{"signal_date": 1, "horizon_sessions": 5,
                           "net_return_pct": 1, "symbol": "A", "feature_x": 0.5}]),
            test_start_signal_date=None,
        )
        self.assertEqual(result["status"], "insufficient_data")

    def test_insufficient_cross_sectional_evidence_is_not_promoted(self):
        frame = pd.DataFrame([
            {"signal_date": 20260001, "horizon_sessions": 5,
             "net_return_pct": 1, "symbol": "A", "feature_x": 0.5}
        ])
        result = summarize_winner_feature_associations(frame, test_start_signal_date=20260001)
        self.assertEqual(result["status"], "insufficient_sample")
        self.assertEqual(result["rows"][0]["status"], "insufficient_sample")


if __name__ == "__main__":
    unittest.main()
