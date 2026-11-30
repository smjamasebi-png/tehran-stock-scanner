import unittest
import pandas as pd
import numpy as np
from unittest.mock import patch

from data.backtest import run_walk_forward_backtest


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

    def test_rejects_unknown_instrument_type_and_bad_cost(self):
        frame = synthetic_history(100)
        with self.assertRaises(ValueError):
            run_walk_forward_backtest(frame, instrument_type="mixed")
        with self.assertRaises(ValueError):
            run_walk_forward_backtest(frame, round_trip_cost_bps=-1)


if __name__ == "__main__":
    unittest.main()
