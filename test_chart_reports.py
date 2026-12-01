"""Unit tests for automatic channel and scenario chart calculations."""
import unittest
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from data.chart_reports import calculate_channel_projection, render_symbol_chart, generate_chart_pack


class ChartReportTests(unittest.TestCase):
    def make_history(self, n=300):
        x = np.arange(n, dtype=float)
        close = 1000 * np.exp(0.0015 * x + 0.015 * np.sin(x / 8))
        return pd.DataFrame({
            "date": 14000000 + x.astype(int),
            "close": close,
            "high": close * 1.015,
            "low": close * 0.985,
        })

    def test_multi_horizon_channel_and_scenarios_are_positive(self):
        history = self.make_history()
        result = calculate_channel_projection(history, 120, 30)
        self.assertEqual(len(result["close"]), 120)
        self.assertEqual(len(result["future_x"]), 31)
        self.assertTrue(np.all(result["channel_upper"] > result["channel_lower"]))
        self.assertTrue(np.all(result["bull"] >= result["base"]))
        self.assertTrue(np.all(result["bear"] <= result["base"]))
        self.assertTrue(np.all(result["base"] > 0))

    def test_projection_uses_only_requested_trailing_history(self):
        history = self.make_history()
        first = calculate_channel_projection(history, 60, 15)
        changed = history.copy()
        changed.loc[changed.index < 240, "close"] *= 50
        second = calculate_channel_projection(changed, 60, 15)
        np.testing.assert_allclose(first["close"], second["close"])
        np.testing.assert_allclose(first["base"], second["base"])

    def test_insufficient_history_is_rejected(self):
        with self.assertRaises(ValueError):
            calculate_channel_projection(self.make_history(20), 60, 15)

    def test_render_chart_creates_png_and_manifest(self):
        history = self.make_history()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            chart = root / "sample.png"
            rendered = render_symbol_chart(
                history, "TEST", "123456", chart,
                {"entry_reference": 1200, "stop_loss_reference": 1100,
                 "target_1_2R": 1400, "target_2_3R": 1500,
                 "target_3_4R": 1600, "support_20": 1150,
                 "resistance_20": 1300},
            )
            self.assertTrue(chart.exists())
            self.assertGreater(chart.stat().st_size, 1000)
            self.assertEqual(len(rendered["horizons"]), 3)

            pack = generate_chart_pack(
                [{"symbol": "TEST", "ins_code": "123456"}],
                {"123456": history}, root / "pack", "stock",
            )
            self.assertEqual(pack["charts_generated"], 1)
            self.assertEqual(pack["charts_failed"], 0)
            self.assertTrue(Path(pack["manifest_json"]).exists())


if __name__ == "__main__":
    unittest.main()
