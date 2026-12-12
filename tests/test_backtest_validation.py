import unittest
import pandas as pd

from data.backtest_validation import chronological_holdout_validation


def trade_rows(days=20):
    rows = []
    for day in range(1, days + 1):
        for symbol, offset in (("AAA", 0.1), ("BBB", -0.1)):
            rows.append({
                "signal_date": 20260000 + day,
                "entry_date": 20260000 + day + 1,
                "exit_date": 20260000 + day + 6,
                "horizon_sessions": 5,
                "net_return_pct": float(day) / 10 + offset,
                "composite_score": 40 + day * 3,
                "technical_score": 80 - day * 2,
                "symbol": symbol,
            })
    return pd.DataFrame(rows)


class ChronologicalHoldoutValidationTests(unittest.TestCase):
    def test_creates_chronological_train_and_test_with_verified_exit_embargo(self):
        result = chronological_holdout_validation(trade_rows(), test_fraction=0.30)
        self.assertEqual(result["status"], "completed")
        audit = result["audit"]
        self.assertGreater(audit["train_rows_after_exit_embargo"], 0)
        self.assertGreater(audit["test_rows"], 0)
        self.assertGreater(audit["purged_training_rows"], 0)
        self.assertTrue(audit["embargo_verified"])
        self.assertEqual(audit["train_exit_embargo_violations"], 0)
        self.assertLess(audit["max_train_exit_date"], audit["min_test_signal_date"])
        self.assertEqual(audit["min_test_signal_date"], audit["split_signal_date"])
        self.assertEqual(
            audit["embargo_rule"],
            "training exit_date must be strictly earlier than first test signal_date",
        )

    def test_nested_validation_uses_only_outer_training_period_with_embargo(self):
        result = chronological_holdout_validation(trade_rows(days=60), test_fraction=0.30)
        nested = result["audit"]["nested_training_validation"]
        self.assertEqual(nested["status"], "completed")
        self.assertTrue(nested["embargo_verified"])
        self.assertTrue(nested["validation_is_subset_of_outer_train"])
        self.assertLess(nested["max_fit_exit_date"], nested["min_validation_signal_date"])
        self.assertLess(nested["max_validation_signal_date"], result["audit"]["split_signal_date"])
        partitions = {row["partition"] for row in result["summary"]}
        self.assertIn("train_fit", partitions)
        self.assertIn("train_validation", partitions)
        self.assertIn("test", partitions)

    def test_trade_exiting_on_split_date_is_purged(self):
        rows = []
        for day in range(1, 11):
            rows.append({
                "signal_date": 20260000 + day,
                "entry_date": 20260000 + day + 1,
                "exit_date": 20260000 + day + 6,
                "horizon_sessions": 5,
                "net_return_pct": 1.0,
                "composite_score": 60.0,
                "symbol": "AAA",
            })
        result = chronological_holdout_validation(pd.DataFrame(rows), test_fraction=0.30)
        audit = result["audit"]
        self.assertEqual(audit["split_signal_date"], 20260008)
        self.assertTrue(audit["embargo_verified"])
        self.assertLess(audit["max_train_exit_date"], 20260008)
        self.assertGreater(audit["purged_training_rows"], 0)

    def test_reports_trade_weighted_and_equal_symbol_weighted_metrics(self):
        result = chronological_holdout_validation(trade_rows(), test_fraction=0.30)
        test_rows = [row for row in result["summary"] if row["partition"] == "test"]
        self.assertEqual(len(test_rows), 1)
        self.assertEqual(test_rows[0]["symbols"], 2)
        self.assertIn("equal_weight_symbol_mean_net_return_pct", test_rows[0])
        self.assertIn("score_return_spearman", test_rows[0])
        self.assertIn("technical_score_return_spearman", test_rows[0])

    def test_missing_columns_are_reported_without_exception(self):
        result = chronological_holdout_validation(pd.DataFrame([{"symbol": "AAA"}]))
        self.assertEqual(result["status"], "missing_trades_or_columns")

    def test_requires_enough_distinct_signal_dates(self):
        frame = trade_rows().iloc[:8].copy()
        result = chronological_holdout_validation(frame, min_unique_dates=10)
        self.assertEqual(result["status"], "insufficient_unique_signal_dates")

    def test_rejects_invalid_test_fraction(self):
        with self.assertRaises(ValueError):
            chronological_holdout_validation(trade_rows(), test_fraction=0.8)


    def test_reports_same_date_cross_sectional_rank_metrics(self):
        rows = []
        for day in range(1, 21):
            for rank in range(10):
                rows.append({
                    "signal_date": 20260000 + day,
                    "entry_date": 20260000 + day + 1,
                    "exit_date": 20260000 + day + 6,
                    "horizon_sessions": 5,
                    "net_return_pct": float(rank),
                    "composite_score": float(rank * 10),
                    "technical_score": float(rank * 8),
                    "family_trend_score": float(rank * 10),
                    "family_momentum_score": float((9 - rank) * 10),
                    "family_participation_score": float(rank * 5),
                    "family_trend_strength_score": float(rank * 7),
                    "symbol": f"S{rank:02d}",
                })
        result = chronological_holdout_validation(pd.DataFrame(rows), test_fraction=0.30)
        test_row = next(row for row in result["summary"] if row["partition"] == "test")
        self.assertGreater(test_row["cross_sectional_dates"], 0)
        self.assertGreater(test_row["cross_sectional_composite_spearman_mean"], 0.9)
        self.assertGreater(test_row["cross_sectional_technical_spearman_mean"], 0.9)
        self.assertGreater(test_row["cross_sectional_trend_spearman_mean"], 0.9)
        self.assertLess(test_row["cross_sectional_momentum_spearman_mean"], -0.9)
        self.assertGreater(test_row["cross_sectional_trend_positive_day_fraction"], 0.99)
        self.assertLess(test_row["cross_sectional_momentum_positive_day_fraction"], 0.01)
        self.assertGreater(test_row["cross_sectional_top_bottom_return_spread_pct"], 0)


if __name__ == "__main__":
    unittest.main()
