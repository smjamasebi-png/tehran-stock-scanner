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


    def test_duplicate_signals_do_not_overweight_a_symbol_in_cross_sections(self):
        rows = []
        for day in range(1, 13):
            for rank in range(10):
                row = {
                    "signal_date": 20260000 + day,
                    "horizon_sessions": 5,
                    "net_return_pct": float(rank),
                    "symbol": f"S{rank:02d}",
                    "feature_trend": float(rank),
                }
                rows.append(row)
                if rank == 0:
                    # An identical second signal for the same symbol/date/horizon
                    # must not count as another independent cross-sectional name.
                    rows.append(dict(row))

        result = summarize_winner_feature_associations(
            pd.DataFrame(rows), test_start_signal_date=20260001,
            min_observations=30, min_cross_sectional_dates=10,
        )
        trend = result["rows"][0]
        self.assertEqual(result["status"], "completed_descriptive_only")
        self.assertEqual(result["audit"]["input_test_rows"], 132)
        self.assertEqual(result["audit"]["symbol_date_horizon_observations"], 120)
        self.assertEqual(result["audit"]["duplicate_signal_rows_collapsed"], 12)
        self.assertEqual(trend["observations"], 120)
        self.assertEqual(trend["cross_sectional_dates"], 12)
        self.assertAlmostEqual(
            trend["mean_top_minus_bottom_feature_quintile_return_pct"], 8.0
        )

    def test_cross_sections_smaller_than_ten_symbols_are_excluded(self):
        rows = []
        for day in range(1, 13):
            for rank in range(5):
                row = {
                    "signal_date": 20260000 + day,
                    "horizon_sessions": 5,
                    "net_return_pct": float(rank),
                    "symbol": f"S{rank:02d}",
                    "feature_trend": float(rank),
                }
                rows.extend([dict(row), dict(row), dict(row)])
        result = summarize_winner_feature_associations(
            pd.DataFrame(rows), test_start_signal_date=20260001,
            min_observations=30, min_cross_sectional_dates=10,
        )
        self.assertEqual(result["status"], "insufficient_sample")
        self.assertEqual(result["audit"]["input_test_rows"], 180)
        self.assertEqual(result["audit"]["symbol_date_horizon_observations"], 60)
        self.assertEqual(result["audit"]["duplicate_signal_rows_collapsed"], 120)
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

    def test_five_horizon_research_reports_missing_horizon_as_partial(self):
        rows = []
        for horizon in (5, 10, 20, 60):
            for day in range(1, 13):
                for rank in range(10):
                    rows.append({
                        "signal_date": 20260000 + day,
                        "horizon_sessions": horizon,
                        "net_return_pct": float(rank),
                        "symbol": f"S{rank:02d}",
                        "feature_trend": float(rank),
                    })
        result = summarize_winner_feature_associations(
            pd.DataFrame(rows),
            test_start_signal_date=20260001,
            min_observations=30,
            min_cross_sectional_dates=10,
            required_horizons=(5, 10, 20, 60, 120),
        )
        self.assertEqual(result["status"], "partial_horizon_evidence")
        self.assertEqual(result["audit"]["sufficient_horizons"], [5, 10, 20, 60])
        self.assertEqual(result["audit"]["missing_horizons"], [120])
        self.assertFalse(result["audit"]["all_required_horizons_sufficient"])

    def test_horizon_without_minimum_cross_sectional_evidence_is_not_sufficient(self):
        rows = []
        for horizon in (5, 10, 20, 60, 120):
            for day in range(1, 4):
                for rank in range(10):
                    rows.append({
                        "signal_date": 20260000 + day,
                        "horizon_sessions": horizon,
                        "net_return_pct": float(rank),
                        "symbol": f"S{rank:02d}",
                        "feature_trend": float(rank),
                    })
        result = summarize_winner_feature_associations(
            pd.DataFrame(rows),
            test_start_signal_date=20260001,
            min_observations=30,
            min_cross_sectional_dates=10,
            required_horizons=(5, 10, 20, 60, 120),
        )
        self.assertEqual(result["status"], "insufficient_sample")
        self.assertEqual(result["audit"]["insufficient_horizons"], [5, 10, 20, 60, 120])
        self.assertEqual(result["audit"]["missing_horizons"], [])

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


    def test_replication_candidates_require_cross_horizon_directional_agreement(self):
        rows = []
        for horizon in (5, 10, 20, 60, 120):
            for day in range(1, 26):
                for rank in range(10):
                    direction = 1.0 if horizon in (5, 10, 20) else -1.0
                    rows.append({
                        "signal_date": 20260000 + day,
                        "horizon_sessions": horizon,
                        "net_return_pct": direction * float(rank),
                        "symbol": f"S{rank:02d}",
                        "feature_trend": float(rank),
                    })
        result = summarize_winner_feature_associations(
            pd.DataFrame(rows),
            test_start_signal_date=20260001,
            min_observations=30,
            min_cross_sectional_dates=10,
            required_horizons=(5, 10, 20, 60, 120),
        )
        self.assertEqual(len(result["replication_candidates"]), 1)
        candidate = result["replication_candidates"][0]
        self.assertEqual(candidate["feature"], "trend")
        self.assertEqual(candidate["predictive_direction"], "positive")
        self.assertEqual(candidate["supporting_horizons"], [5, 10, 20])
        self.assertEqual(candidate["status"], "replication_candidate_only")
        self.assertFalse(candidate["live_score_affected"])
        self.assertFalse(candidate["weight_change_approved"])
        self.assertEqual(result["replication_candidate_policy"]["minimum_supporting_horizons"], 3)

    def test_replication_candidate_is_not_promoted_with_too_few_dates(self):
        rows = [
            {
                "signal_date": 20260000 + day,
                "horizon_sessions": horizon,
                "net_return_pct": float(rank),
                "symbol": f"S{rank:02d}",
                "feature_trend": float(rank),
            }
            for horizon in (5, 10, 20, 60, 120)
            for day in range(1, 6)
            for rank in range(10)
        ]
        result = summarize_winner_feature_associations(
            pd.DataFrame(rows),
            test_start_signal_date=20260001,
            min_observations=1,
            min_cross_sectional_dates=1,
            required_horizons=(5, 10, 20, 60, 120),
        )
        self.assertEqual(result["replication_candidates"], [])



if __name__ == "__main__":
    unittest.main()
