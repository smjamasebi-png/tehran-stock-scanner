import tempfile
import unittest
from pathlib import Path

import pandas as pd

from scripts.reconstruct_historical_snapshot import reconstruct_snapshot


class HistoricalSnapshotImportTests(unittest.TestCase):
    def _frame(self, count=135):
        dates = pd.bdate_range("2026-06-01", periods=count + 1)
        rows = []
        for i, date in enumerate(dates[:count]):
            close = 1000.0 + i * 2.0 + (i % 7)
            rows.append({
                "ins_code": "123456789", "symbol": "TEST",
                "date": date.strftime("%Y%m%d"),
                "open": close - 1, "high": close + 3,
                "low": close - 3, "close": close,
                "volume": 100000 + i * 100,
                "yVal": 300,
            })
        return pd.DataFrame(rows), dates

    def test_future_rows_are_excluded_and_exact_asof_close_is_used(self):
        frame, dates = self._frame()
        as_of = dates[134].strftime("%Y%m%d")
        future_close = 999999.0
        frame.loc[len(frame)] = {
            "ins_code": "123456789", "symbol": "TEST",
            "date": dates[135].strftime("%Y%m%d"),
            "open": future_close - 1, "high": future_close + 3,
            "low": future_close - 3, "close": future_close,
            "volume": 999999999, "yVal": 300,
        }
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "input.csv"
            out = Path(temp) / "out"
            frame.to_csv(source, index=False)
            audit = reconstruct_snapshot(source, as_of, out)
            result = pd.read_csv(out / "historical_technical_ranking.csv")
            self.assertEqual(audit["status"], "completed_with_results")
            self.assertEqual(audit["future_rows_excluded"], 1)
            self.assertEqual(audit["symbols_with_scores"], 1)
            self.assertEqual(result.iloc[0]["as_of_date"], int(as_of))
            self.assertEqual(result.iloc[0]["close"], frame.iloc[134]["close"])
            self.assertNotEqual(result.iloc[0]["close"], future_close)

    def test_missing_exact_asof_bar_is_rejected(self):
        frame, dates = self._frame()
        as_of = dates[135].strftime("%Y%m%d")
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "input.csv"
            out = Path(temp) / "out"
            frame.to_csv(source, index=False)
            audit = reconstruct_snapshot(source, as_of, out)
            self.assertEqual(audit["status"], "no_eligible_symbols")
            self.assertEqual(audit["rejected"][0]["status"], "missing_as_of_session")

    def test_duplicate_symbol_session_is_rejected(self):
        frame, dates = self._frame()
        as_of = dates[134].strftime("%Y%m%d")
        frame = pd.concat([frame, frame.iloc[[-1]]], ignore_index=True)
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "input.csv"
            out = Path(temp) / "out"
            frame.to_csv(source, index=False)
            audit = reconstruct_snapshot(source, as_of, out)
            self.assertEqual(audit["rejected"][0]["status"], "duplicate_sessions")

    def test_non_common_stock_yval_is_rejected(self):
        frame, dates = self._frame()
        as_of = dates[134].strftime("%Y%m%d")
        frame["yVal"] = 301
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "input.csv"
            out = Path(temp) / "out"
            frame.to_csv(source, index=False)
            audit = reconstruct_snapshot(source, as_of, out)
            self.assertEqual(audit["rejected"][0]["status"], "not_common_stock_yval_300")


    def test_missing_yval_classification_is_rejected_when_column_exists(self):
        frame, dates = self._frame()
        as_of = dates[134].strftime("%Y%m%d")
        frame.loc[10, "yVal"] = None
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "input.csv"
            out = Path(temp) / "out"
            frame.to_csv(source, index=False)
            audit = reconstruct_snapshot(source, as_of, out)
            self.assertEqual(audit["rejected"][0]["status"], "not_common_stock_yval_300")


if __name__ == "__main__":
    unittest.main()
