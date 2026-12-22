import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timezone

import pandas as pd

from data.universe_snapshot import audit_universe_history_archive, build_universe_snapshot


class UniverseSnapshotTests(unittest.TestCase):
    def test_tehran_session_date_handles_utc_year_boundary(self):
        regular = pd.DataFrame([{"ins_code": "100", "symbol": "AAA"}])
        special = pd.DataFrame(columns=["ins_code", "symbol"])
        snapshot, audit = build_universe_snapshot(
            regular,
            special,
            run_id=123,
            event_name="schedule",
            schedule="0 10 * * 0-3,6",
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
        self.assertEqual(audit["duplicate_identity_disagreement_groups"], 1)
        self.assertIsNone(audit["distinct_company_count"])
        self.assertEqual(audit["company_identity_status"], "unavailable_no_recognized_company_identifier")

    def test_duplicate_identity_disagreements_are_audited_not_silently_hidden(self):
        regular = pd.DataFrame([
            {"ins_code": "100", "symbol": "AAA", "name": "Alpha", "company_id": "CO-1"},
        ])
        special = pd.DataFrame([
            {"ins_code": "100", "symbol": "BBB3", "name": "Beta", "company_id": "CO-2",
             "special_market_classification": "odd_lot_variant"},
        ])
        snapshot, audit = build_universe_snapshot(
            regular, special, run_id=7,
            captured_at_utc=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(len(snapshot), 1)
        self.assertEqual(snapshot.iloc[0]["symbol"], "AAA")
        self.assertEqual(audit["duplicate_identity_disagreement_groups"], 1)
        disagreement = audit["duplicate_identity_disagreements_sample"][0]
        self.assertEqual(disagreement["ins_code"], "100")
        self.assertEqual(disagreement["differing_fields"]["symbol"], ["AAA", "BBB3"])
        self.assertEqual(disagreement["differing_fields"]["company_id"], ["CO-1", "CO-2"])
        self.assertIsNone(audit["distinct_company_count"])
        self.assertEqual(audit["company_identity_status"], "identity_conflict")

    def test_null_like_ticker_values_are_not_counted_as_symbols(self):
        _, audit = build_universe_snapshot(
            pd.DataFrame([
                {"ins_code": "100", "symbol": "AAA"},
                {"ins_code": "200", "symbol": "null"},
                {"ins_code": "300", "symbol": "<NA>"},
                {"ins_code": "400", "symbol": "NaN"},
                {"ins_code": "500", "symbol": "None"},
                {"ins_code": "600", "symbol": "NaT"},
            ]),
            pd.DataFrame(columns=["ins_code", "symbol"]),
            run_id=12,
            captured_at_utc=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(audit["unique_ticker_symbols"], 1)

    def test_ticker_count_is_not_mislabeled_as_company_count(self):
        snapshot, audit = build_universe_snapshot(
            pd.DataFrame([
                {"ins_code": "100", "symbol": "AAA"},
                {"ins_code": "200", "symbol": "AAA"},
                {"ins_code": "300", "symbol": "BBB"},
            ]),
            pd.DataFrame(columns=["ins_code", "symbol"]),
            run_id=8,
            captured_at_utc=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(audit["unique_instrument_codes"], 3)
        self.assertEqual(audit["unique_ticker_symbols"], 2)
        self.assertIsNone(audit["distinct_company_count"])
        self.assertIn("not guaranteed", audit["identity_metric_note"])


    def test_distinct_company_count_uses_recognized_identifier_not_instrument_count(self):
        snapshot, audit = build_universe_snapshot(
            pd.DataFrame([
                {"ins_code": "100", "symbol": "AAA", "company_id": "CO-1"},
                {"ins_code": "200", "symbol": "AAA2", "company_id": "CO-1"},
                {"ins_code": "300", "symbol": "BBB", "company_id": "CO-2"},
            ]),
            pd.DataFrame(columns=["ins_code", "symbol", "company_id"]),
            run_id=9,
            captured_at_utc=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(audit["unique_instrument_codes"], 3)
        self.assertEqual(audit["distinct_company_count"], 2)
        self.assertEqual(audit["company_identity_status"], "recognized_identifier_available")


    def test_partial_company_identifier_coverage_does_not_publish_total(self):
        snapshot, audit = build_universe_snapshot(
            pd.DataFrame([
                {"ins_code": "100", "symbol": "AAA", "company_id": "CO-1"},
                {"ins_code": "200", "symbol": "BBB", "company_id": ""},
                {"ins_code": "300", "symbol": "CCC", "company_id": "CO-2"},
            ]),
            pd.DataFrame(columns=["ins_code", "symbol", "company_id"]),
            run_id=10,
            captured_at_utc=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
        )
        self.assertIsNone(audit["distinct_company_count"])
        self.assertEqual(audit["company_identity_status"], "partial_identifier_coverage")
        self.assertEqual(audit["company_identity_rows_with_id"], 2)
        self.assertAlmostEqual(audit["company_identity_coverage_pct"], 66.67)

    def test_null_like_company_identifier_sentinels_do_not_count_as_ids(self):
        snapshot, audit = build_universe_snapshot(
            pd.DataFrame([
                {"ins_code": "100", "symbol": "AAA", "company_id": "CO-1"},
                {"ins_code": "200", "symbol": "BBB", "company_id": "null"},
                {"ins_code": "300", "symbol": "CCC", "company_id": "CO-2"},
                {"ins_code": "400", "symbol": "DDD", "company_id": "<NA>"},
                {"ins_code": "500", "symbol": "EEE", "company_id": "NaN"},
                {"ins_code": "600", "symbol": "FFF", "company_id": "None"},
                {"ins_code": "700", "symbol": "GGG", "company_id": "NaT"},
            ]),
            pd.DataFrame(columns=["ins_code", "symbol", "company_id"]),
            run_id=11,
            captured_at_utc=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
        )
        self.assertIsNone(audit["distinct_company_count"])
        self.assertEqual(audit["company_identity_status"], "partial_identifier_coverage")
        self.assertEqual(audit["company_identity_rows_with_id"], 2)
        self.assertAlmostEqual(audit["company_identity_coverage_pct"], 28.57)

    def test_archive_audit_fails_closed_when_history_is_too_short(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for index, date in enumerate(("20261201", "20261203")):
                pd.DataFrame([{
                    "ins_code": str(100 + index),
                    "snapshot_run_id": str(index),
                    "snapshot_created_at_utc": f"{date[:4]}-{date[4:6]}-{date[6:]}T10:00:00+00:00",
                    "snapshot_session_date_tehran": date,
                    "snapshot_capture_type": "scheduled_after_close",
                }]).to_csv(root / f"market-universe-{index}.csv", index=False)
            audit = audit_universe_history_archive(root)
        self.assertEqual(audit["status"], "not_ready")
        self.assertIn("insufficient_distinct_after_close_dates", audit["failure_reasons"])
        self.assertIn("insufficient_calendar_span", audit["failure_reasons"])
        self.assertFalse(audit["point_in_time_backtest_performed"])

    def test_archive_audit_requires_scheduled_provenance_and_unique_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pd.DataFrame([
                {
                    "ins_code": "100", "snapshot_run_id": "1",
                    "snapshot_created_at_utc": "2026-12-03T10:00:00+00:00",
                    "snapshot_session_date_tehran": "20261203",
                    "snapshot_capture_type": "manual_dispatch",
                },
                {
                    "ins_code": "100", "snapshot_run_id": "1",
                    "snapshot_created_at_utc": "2026-12-03T10:00:00+00:00",
                    "snapshot_session_date_tehran": "20261203",
                    "snapshot_capture_type": "manual_dispatch",
                },
            ]).to_csv(root / "market-universe-1.csv", index=False)
            audit = audit_universe_history_archive(root)
        self.assertEqual(audit["invalid_snapshot_files"], 1)
        self.assertIn("invalid_snapshot_provenance_or_identity", audit["failure_reasons"])

    def test_archive_audit_marks_sufficient_scheduled_history_ready_for_reconstruction(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            dates = pd.date_range("2026-01-01", periods=60, freq="2D")
            for index, date in enumerate(dates):
                pd.DataFrame([{
                    "ins_code": str(100 + index),
                    "snapshot_run_id": str(index),
                    "snapshot_created_at_utc": date.strftime("%Y-%m-%dT10:00:00+00:00"),
                    "snapshot_session_date_tehran": date.strftime("%Y%m%d"),
                    "snapshot_capture_type": "scheduled_after_close",
                }]).to_csv(root / f"market-universe-{index}.csv", index=False)
            audit = audit_universe_history_archive(root)
        self.assertEqual(audit["status"], "ready_for_point_in_time_reconstruction")
        self.assertEqual(audit["distinct_after_close_dates"], 60)
        self.assertGreaterEqual(audit["calendar_span_days"], 90)
        self.assertFalse(audit["point_in_time_backtest_performed"])
        self.assertEqual(audit["valid_snapshot_files"], 60)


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
