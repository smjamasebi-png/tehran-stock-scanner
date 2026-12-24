import unittest
import pandas as pd
import numpy as np
from unittest.mock import patch

from data.backtest import DEFAULT_HORIZONS, run_walk_forward_backtest, run_composite_score_walk_forward, simulate_staged_exit


def synthetic_history(n=110):
    x = np.arange(n, dtype=float)
    close = 100 + 0.2 * x + 3 * np.sin(x / 4)
    return pd.DataFrame({
        "date": [14000101 + i for i in range(n)],
        "open": close - 0.2,
        "high": close + 1.0,
        "low": close - 1.0,
        "close": close,
        "volume": 10000 + x * 10,
    })


class WalkForwardBacktestTests(unittest.TestCase):
    def test_indicator_values_from_full_history_match_each_historical_prefix(self):
        from data.indicators import calculate_indicators

        frame = synthetic_history(180)
        full = calculate_indicators(frame)
        for end in (59, 89, 119, 159, 179):
            prefix = calculate_indicators(frame.iloc[:end + 1].copy())
            expected = prefix.iloc[-1]
            actual = full.iloc[end]
            for column in full.columns:
                left = expected[column]
                right = actual[column]
                if pd.isna(left) and pd.isna(right):
                    continue
                if isinstance(left, (int, float, np.number)) and isinstance(right, (int, float, np.number)):
                    self.assertAlmostEqual(float(left), float(right), places=8, msg=f"{column} at {end}")
                else:
                    self.assertEqual(left, right, f"{column} at {end}")


    def test_default_backtest_horizons_cover_short_and_medium_term(self):
        self.assertEqual(DEFAULT_HORIZONS, (5, 10, 20, 60, 120))

    def test_requires_valid_history_and_columns(self):
        result = run_walk_forward_backtest(pd.DataFrame())
        self.assertEqual(result["status"], "missing_history_or_columns")

    def test_short_history_is_not_backtested(self):
        result = run_walk_forward_backtest(synthetic_history(40), min_history=40)
        self.assertEqual(result["status"], "insufficient_history")

    def test_invalid_prices_are_excluded(self):
        frame = synthetic_history(100)
        frame.loc[10, "open"] = 0
        result = run_walk_forward_backtest(frame, min_history=60, horizons=(5,))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["audit"]["excluded_invalid_rows"], 1)

    def test_zero_volume_rows_are_excluded_and_reported(self):
        frame = synthetic_history(100)
        frame.loc[12, "volume"] = 0
        result = run_walk_forward_backtest(frame, min_history=60, horizons=(5,))
        quality = result["audit"]["quality"]
        self.assertEqual(quality["zero_volume_non_trading_rows"], 1)
        self.assertEqual(result["audit"]["excluded_invalid_rows"], 1)
        self.assertEqual(result["audit"]["usable_rows"], 99)

    def test_open_and_close_outside_daily_range_are_counted_separately(self):
        frame = synthetic_history(100)
        frame.loc[12, "open"] = frame.loc[12, "high"] + 5
        frame.loc[13, "close"] = frame.loc[13, "low"] - 5
        result = run_walk_forward_backtest(frame, min_history=60, horizons=(5,))
        quality = result["audit"]["quality"]
        self.assertEqual(quality["open_outside_high_low_rows"], 1)
        self.assertEqual(quality["close_outside_high_low_rows"], 1)
        self.assertEqual(result["audit"]["excluded_invalid_rows"], 1)
        self.assertEqual(result["audit"]["usable_rows"], 99)

    def test_duplicate_dates_are_reported_before_deduplication(self):
        frame = synthetic_history(100)
        duplicate = frame.iloc[[10]].copy()
        frame = pd.concat([frame, duplicate], ignore_index=True)
        result = run_walk_forward_backtest(frame, min_history=60, horizons=(5,))
        self.assertEqual(result["audit"]["input_rows"], 101)
        self.assertEqual(result["audit"]["quality"]["duplicate_date_rows_removed"], 1)
        self.assertEqual(result["audit"]["quality"]["rows_after_date_deduplication"], 100)

    def test_stock_and_fund_universes_are_explicit(self):
        frame = synthetic_history(100)
        stock = run_walk_forward_backtest(frame, instrument_type="stock", min_history=60, horizons=(5,))
        fund = run_walk_forward_backtest(frame, instrument_type="fund", min_history=60, horizons=(5,))
        self.assertEqual(stock["audit"]["instrument_type"], "stock")
        self.assertEqual(fund["audit"]["instrument_type"], "fund")
        self.assertTrue(all(x["instrument_type"] == "stock" for x in stock["trades"]))
        self.assertTrue(all(x["instrument_type"] == "fund" for x in fund["trades"]))

    def test_cost_is_deducted_from_net_return(self):
        frame = synthetic_history(100)
        result = run_walk_forward_backtest(frame, min_history=60, horizons=(5,), round_trip_cost_bps=100)
        for trade in result["trades"]:
            self.assertAlmostEqual(trade["gross_return_pct"] - trade["net_return_pct"], 1.0, places=3)

    def test_next_session_open_and_horizon_exit_are_used(self):
        frame = synthetic_history(100)
        fixed_signal = [{
            "name": "test_pattern", "direction": "bullish",
            "status": "confirmed", "source": "classical",
            "pivot_indices": [5, 10, 15], "confidence": 0.8,
        }]
        with patch("data.backtest._collect_confirmed_signals", return_value=fixed_signal):
            result = run_walk_forward_backtest(frame, min_history=60, horizons=(5,))
        self.assertEqual(len(result["trades"]), 1)
        trade = result["trades"][0]
        signal_position = frame.index[frame["date"] == trade["signal_date"]][0]
        entry_position = signal_position + 1
        exit_position = entry_position + 4
        self.assertEqual(trade["entry_date"], int(frame.iloc[entry_position]["date"]))
        self.assertEqual(trade["exit_date"], int(frame.iloc[exit_position]["date"]))
        self.assertEqual(trade["entry_open"], float(frame.iloc[entry_position]["open"]))

    def test_staged_exit_takes_three_targets_with_40_30_30_weights(self):
        frame = pd.DataFrame([
            {"date": 20250101, "open": 100, "high": 109, "low": 99, "close": 108},
            {"date": 20250102, "open": 108, "high": 113, "low": 107, "close": 112},
            {"date": 20250103, "open": 112, "high": 117, "low": 111, "close": 116},
        ])
        result = simulate_staged_exit(frame, 0, "bullish", 100, 2, 3)
        self.assertAlmostEqual(result["gross_return_pct"], 5.8, places=4)
        self.assertEqual([x["weight"] for x in result["fills"][:3]], [0.4, 0.3, 0.3])
        self.assertEqual(result["exit_reason"], "all_targets")

    def test_staged_exit_assumes_stop_first_when_stop_and_target_hit_same_bar(self):
        frame = pd.DataFrame([
            {"date": 20250101, "open": 100, "high": 110, "low": 97, "close": 105},
        ])
        result = simulate_staged_exit(frame, 0, "bullish", 100, 2, 1)
        self.assertEqual(result["gross_return_pct"], -2.0)
        self.assertEqual(result["exit_reason"], "stop")
        self.assertEqual(result["fills"][0]["kind"], "stop")

    def test_staged_exit_gap_through_stop_fills_at_open(self):
        frame = pd.DataFrame([
            {"date": 20250101, "open": 95, "high": 99, "low": 94, "close": 96},
        ])
        result = simulate_staged_exit(frame, 0, "bullish", 100, 2, 1)
        self.assertEqual(result["gross_return_pct"], -5.0)
        self.assertEqual(result["fills"][0]["price"], 95.0)

    def test_staged_exit_supports_bearish_positions(self):
        frame = pd.DataFrame([
            {"date": 20250101, "open": 100, "high": 101, "low": 91, "close": 92},
            {"date": 20250102, "open": 92, "high": 93, "low": 85, "close": 86},
        ])
        result = simulate_staged_exit(frame, 0, "bearish", 100, 2, 2)
        self.assertAlmostEqual(result["gross_return_pct"], 5.8, places=4)

    def test_rejects_unknown_instrument_type_and_bad_cost(self):
        frame = synthetic_history(100)
        with self.assertRaises(ValueError):
            run_walk_forward_backtest(frame, instrument_type="mixed")
        with self.assertRaises(ValueError):
            run_walk_forward_backtest(frame, round_trip_cost_bps=-1)


    def test_composite_backtest_keeps_official_close_outside_intraday_range(self):
        frame = synthetic_history(125)
        frame.loc[70, "close"] = frame.loc[70, "high"] + 3
        result = run_composite_score_walk_forward(frame, min_history=60, horizons=(5,))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["audit"]["close_outside_high_low_rows"], 1)
        self.assertEqual(result["audit"]["usable_rows"], 125)


if __name__ == "__main__":
    unittest.main()


class CompositeWalkForwardTests(unittest.TestCase):
    def test_composite_backtest_uses_prefix_only_and_next_open(self):
        frame = synthetic_history(125)
        result = run_composite_score_walk_forward(frame, min_history=60, horizons=(5,), round_trip_cost_bps=100)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["audit"]["lookahead_policy"].split(";")[0],
                         "each score uses only the historical prefix through signal_date")
        self.assertTrue(all(x["entry_date"] > x["signal_date"] for x in result["trades"]))
        self.assertTrue(all(abs((x["gross_return_pct"] - x["net_return_pct"]) - 1.0) < 0.001
                            for x in result["trades"]))
        if result["trades"]:
            first_date = result["trades"][0]["signal_date"]
            changed = frame.copy()
            changed.loc[changed["date"] > first_date, ["open", "high", "low", "close"]] *= 1.15
            changed_result = run_composite_score_walk_forward(changed, min_history=60, horizons=(5,), round_trip_cost_bps=100)
            original_row = next(x for x in result["trades"] if x["signal_date"] == first_date)
            changed_row = next(x for x in changed_result["trades"] if x["signal_date"] == first_date)
            self.assertEqual(original_row["composite_score"], changed_row["composite_score"])
