import unittest

import pandas as pd

from data.backtest import historical_relative_strength_for_prefix


class HistoricalRelativeStrengthTests(unittest.TestCase):
    def test_uses_same_date_prefix_and_ignores_future_benchmark_rows(self):
        dates = list(range(1, 22))
        stock = pd.DataFrame({
            "date": dates,
            "close": [100.0 + value for value in range(21)],
        })
        benchmark = pd.DataFrame({
            "date": dates + [22],
            "close": [100.0 + value * 0.5 for value in range(21)] + [10000.0],
        })

        result = historical_relative_strength_for_prefix(
            stock, {"tedpix": benchmark}, windows=(20,)
        )

        metric = result["benchmarks"]["tedpix"]["windows"]["20"]
        self.assertEqual(result["status"], "ok")
        self.assertEqual(metric["as_of_date"], 21)
        self.assertEqual(metric["observations"], 21)
        self.assertAlmostEqual(metric["stock_return_pct"], 20.0)
        self.assertAlmostEqual(metric["benchmark_return_pct"], 10.0)
        self.assertAlmostEqual(metric["excess_return_pct"], 10.0)

    def test_missing_benchmark_dates_are_aligned_by_date(self):
        dates = list(range(1, 23))
        stock = pd.DataFrame({
            "date": dates,
            "close": [100.0 + value for value in range(22)],
        })
        benchmark = pd.DataFrame({
            "date": [date for date in dates if date != 2],
            "close": [100.0 + value * 0.25 for value in range(22) if value != 2],
        })

        result = historical_relative_strength_for_prefix(
            stock, {"equal_weighted": benchmark}, windows=(20,)
        )

        metric = result["benchmarks"]["equal_weighted"]["windows"]["20"]
        self.assertEqual(metric["as_of_date"], 22)
        self.assertEqual(metric["observations"], 21)
        self.assertIsNotNone(metric["excess_return_pct"])

    def test_stale_benchmark_latest_date_is_not_used(self):
        stock = pd.DataFrame({
            "date": list(range(1, 22)),
            "close": [100.0 + value for value in range(21)],
        })
        benchmark = pd.DataFrame({
            "date": list(range(1, 21)),
            "close": [100.0 + value for value in range(20)],
        })
        result = historical_relative_strength_for_prefix(
            stock, {"tedpix": benchmark}, windows=(20,)
        )
        self.assertEqual(result["status"], "benchmark_unavailable")
        self.assertEqual(result["benchmarks"], {})

    def test_unavailable_benchmark_returns_explicit_status(self):
        stock = pd.DataFrame({"date": [1, 2, 3], "close": [10, 11, 12]})
        result = historical_relative_strength_for_prefix(
            stock, {"empty": pd.DataFrame()}, windows=(2,)
        )
        self.assertEqual(result["status"], "benchmark_unavailable")
        self.assertEqual(result["benchmarks"], {})


if __name__ == "__main__":
    unittest.main()
