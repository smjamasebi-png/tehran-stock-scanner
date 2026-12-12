import unittest
from datetime import datetime, timezone

import pandas as pd

from data.universe_snapshot import build_universe_snapshot


class UniverseSnapshotTests(unittest.TestCase):
    def test_tehran_session_date_handles_utc_year_boundary(self):
        regular = pd.DataFrame([{"ins_code": "100", "symbol": "AAA"}])
        special = pd.DataFrame(columns=["ins_code", "symbol"])
        snapshot, audit = build_universe_snapshot(
            regular,
            special,
            run_id=123,
            event_name="schedule",
            schedule="15 9 * * 0-3,6",
            captured_at_utc=datetime(2026, 12, 31, 21, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(audit["snapshot_session_date_tehran"], "20270101")
        self.assertEqual(audit["snapshot_year_tehran"], "2027")
        self.assertEqual(audit["snapshot_capture_type"], "scheduled_after_close")
        self.assertEqual(snapshot.iloc[0]["snapshot_session_date_tehran"], "20270101")

    def test_exact_ins_code_dedup_keeps_regular_row_before_special_variant(self):
        regular = pd.DataFrame([
            {"ins_code": "100", "symbol": "AAA", "name": "regular"},
            {"ins_code": "200", "symbol": "BBB", "name": "regular two"},
        ])
        special = pd.DataFrame([
            {"ins_code": "100", "symbol": "AAA3", "name": "variant", "special_market_classification": "compensation_market_variant"},
            {"ins_code": "300", "symbol": "CCC3", "name": "special", "special_market_classification": "odd"},
            {"ins_code": "", "symbol": "INVALID", "name": "invalid", "special_market_classification": "unknown"},
        ])
        snapshot, audit = build_universe_snapshot(
            regular, special, run_id="run-1", event_name="push",
            captured_at_utc=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(snapshot["ins_code"].tolist(), ["100", "200", "300"])
        self.assertEqual(snapshot.iloc[0]["name"], "regular")
        self.assertEqual(snapshot.iloc[2]["universe_class"], "odd")
        self.assertEqual(audit["duplicate_codes_removed"], 1)
        self.assertEqual(audit["invalid_ins_code_rows_removed"], 1)
        self.assertEqual(audit["snapshot_capture_type"], "push_triggered")

    def test_manual_dispatch_is_not_mislabeled_as_after_close(self):
        snapshot, audit = build_universe_snapshot(
            pd.DataFrame([{"ins_code": "100"}]),
            pd.DataFrame(columns=["ins_code"]),
            run_id=5,
            event_name="workflow_dispatch",
            captured_at_utc=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(audit["snapshot_capture_type"], "manual_dispatch")
        self.assertEqual(snapshot.iloc[0]["snapshot_capture_type"], "manual_dispatch")


if __name__ == "__main__":
    unittest.main()
