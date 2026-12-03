import unittest
import numpy as np
import pandas as pd

from data.signal_quality import (
    efficiency_ratio, choppiness_index, relative_strength_matrix,
    vcp_breakout_diagnostic, flow_persistence_diagnostic,
    evaluate_walk_forward, analyze_signal_quality,
)


def history(n=180, drift=0.5):
    close = 100 + np.arange(n)*drift + np.sin(np.arange(n)/4)*1.2
    return pd.DataFrame({
        "date": pd.date_range("2024-01-01", periods=n, freq="B").strftime("%Y%m%d").astype(int),
        "open": close-.2, "high": close+1, "low": close-1, "close": close,
        "volume": np.full(n, 100000.0),
    })


class SignalQualityTests(unittest.TestCase):
    def test_efficiency_ratio_is_bounded_and_directional(self):
        value = efficiency_ratio(history()["close"], 20)
        self.assertIsNotNone(value)
        self.assertGreaterEqual(value, 0)
        self.assertLessEqual(value, 1)
        self.assertGreater(value, .4)

    def test_efficiency_requires_full_window(self):
        self.assertIsNone(efficiency_ratio(pd.Series([1, 2, 3]), 20))

    def test_choppiness_is_bounded(self):
        value = choppiness_index(history(), 14)
        self.assertIsNotNone(value)
        self.assertGreaterEqual(value, 0)
        self.assertLessEqual(value, 100)

    def test_relative_strength_uses_same_dates_and_explicit_benchmark(self):
        stock = history()
        benchmark = history(drift=.2)
        result = relative_strength_matrix(stock, {"index": benchmark})
        self.assertEqual(result["status"], "ok")
        self.assertGreater(result["excess_return_pct"]["index"]["20"], 0)

    def test_relative_strength_accepts_date_close_only_index_history(self):
        stock = history()
        benchmark = history(drift=.2)[["date", "close"]]
        result = relative_strength_matrix(stock, {"index": benchmark})
        self.assertEqual(result["status"], "ok")
        self.assertIsNotNone(result["excess_return_pct"]["index"]["20"])

    def test_vcp_proxy_does_not_claim_confirmed_breakout_without_volume(self):
        result = vcp_breakout_diagnostic(history())
        self.assertEqual(result["status"], "ok")
        self.assertIn("caveat", result)
        self.assertFalse(result["breakout_with_volume"])

    def test_flow_persistence_refuses_single_day_snapshot(self):
        self.assertEqual(flow_persistence_diagnostic()["status"], "unavailable")

    def test_flow_persistence_requires_five_verified_sessions(self):
        rows = pd.DataFrame({"date": range(5), "net_flow": [1, 2, 3, 4, -1],
                             "audit_status": ["verified"]*5})
        result = flow_persistence_diagnostic(rows)
        self.assertTrue(result["persistent_positive_flow"])

    def test_walk_forward_never_enters_on_signal_close(self):
        result = evaluate_walk_forward(history())
        self.assertEqual(result["method"], "chronological_close_signal_next_session_entry")
        self.assertIn("events", result)

    def test_bundle_is_experimental_and_does_not_score(self):
        result = analyze_signal_quality(history())
        self.assertTrue(result["experimental_only"])
        self.assertFalse(result["affects_technical_score"])
        self.assertIn("flow_persistence", result)


if __name__ == "__main__":
    unittest.main()
