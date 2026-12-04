import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from data.chart_reports import generate_chart_pack


class ChartReportTests(unittest.TestCase):
    def test_chart_pack_renders_with_compact_full_universe_ohlc_history(self):
        x = np.arange(120, dtype=float)
        close = 100.0 + 0.3 * x + 2.0 * np.sin(x / 5.0)
        history = pd.DataFrame({
            "date": [14000101 + i for i in range(120)],
            "close": close,
            "high": close + 1.5,
            "low": close - 1.5,
            "volume": 100000 + (x.astype(int) % 7) * 1000,
        })
        candidates = [{
            "symbol": "TEST",
            "ins_code": "123",
            "trade_plan_by_horizon": {
                "short_term_1_2w": {
                    "entry_reference": float(close[-1]),
                    "pullback_entry_status": "wait_for_deeper_pullback",
                    "breakout_trigger": float(close[-1] + 2),
                    "breakout_retest_zone_low": float(close[-1] + 1),
                    "breakout_retest_zone_high": float(close[-1] + 3),
                    "breakout_stop_loss": float(close[-1] - 4),
                    "breakout_target_1": float(close[-1] + 8),
                    "breakout_target_2": float(close[-1] + 12),
                    "breakout_target_3": float(close[-1] + 16),
                    "support_20": float(close[-1] - 10),
                    "resistance_20": float(close[-1] + 1.5),
                },
                "medium_term_3_6m": {
                    "entry_reference": float(close[-1]),
                    "pullback_entry_status": "unavailable",
                    "breakout_trigger": float(close[-1] + 4),
                    "breakout_retest_zone_low": float(close[-1] + 3),
                    "breakout_retest_zone_high": float(close[-1] + 5),
                    "breakout_stop_loss": float(close[-1] - 6),
                    "breakout_target_1": float(close[-1] + 12),
                    "breakout_target_2": float(close[-1] + 18),
                    "breakout_target_3": float(close[-1] + 24),
                    "support_120": float(close[-1] - 20),
                    "resistance_120": float(close[-1] + 3.5),
                },
            },
        }]
        with tempfile.TemporaryDirectory() as folder:
            result = generate_chart_pack(candidates, {"123": history}, folder, "stock")
            self.assertEqual(result["charts_generated"], 1)
            self.assertEqual(result["charts_failed"], 0)
            self.assertTrue(Path(result["charts"][0]["chart_file"]).exists())
            self.assertEqual(result["charts"][0]["symbol"], "TEST")
            self.assertTrue(result["charts"][0]["trade_plan_included"])
            self.assertEqual(
                result["charts"][0]["trade_plan_horizons"],
                ["short_term_1_2w", "medium_term_3_6m"],
            )


if __name__ == "__main__":
    unittest.main()
