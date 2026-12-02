import json
import tempfile
import unittest
from pathlib import Path

from scripts.archive_reports import build_snapshot, write_snapshot


class ReportSnapshotTests(unittest.TestCase):
    def test_builds_compact_snapshot_from_selected_fields_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "reports"
            root.mkdir()
            (root / "scan_summary.json").write_text(json.dumps({
                "generated_at_utc": "2026-12-02T18:00:00Z",
                "market_instruments": 641, "scored_symbols": 476,
                "strong_symbols": 224, "watch_symbols": 192,
                "insufficient_history": 165, "errors": 0,
                "candidates": [{"huge": "not copied"}],
                "candidate_lists": {"counts": {"top_20_stocks": 20}},
            }), encoding="utf-8")
            (root / "fund_summary.json").write_text(json.dumps({
                "fund_units_scanned": 15, "funds_scored": 15,
                "nav_status": "not_included_no_verified_nav_feed",
            }), encoding="utf-8")
            (root / "investor_report.json").write_text(json.dumps({
                "charts_validated": 19, "charts_expected": 20,
                "chart_missing": ["شلعاب"], "huge_image_payload": "do not copy",
            }), encoding="utf-8")
            (root / "top_20_stocks.csv").write_text(
                "rank,symbol,ins_code,close,score,private_unneeded_field\n"
                "1,TEST,123,1000,90,ignored\n", encoding="utf-8"
            )
            (root / "fund_candidates.csv").write_text(
                "symbol,ins_code,score,nav_status\nFUND,456,80,missing\n", encoding="utf-8"
            )
            (root / "scan_progress.json").write_text('{"stage":"live"}', encoding="utf-8")

            snapshot = build_snapshot(root, "789", "abcdef", "schedule")

            self.assertEqual(snapshot["run_id"], "789")
            self.assertEqual(snapshot["market"]["scored_symbols"], 476)
            self.assertEqual(snapshot["candidate_counts"]["top_20_stocks"], 20)
            self.assertEqual(snapshot["stock_candidates"][0]["symbol"], "TEST")
            self.assertNotIn("private_unneeded_field", snapshot["stock_candidates"][0])
            self.assertNotIn("candidates", snapshot["market"])
            self.assertEqual(snapshot["investor_report"]["charts_validated"], 19)
            self.assertEqual(snapshot["fund_candidates"][0]["symbol"], "FUND")
            self.assertIn("ready_for_entry_review_10.csv", snapshot["missing_reports"])
            self.assertEqual(snapshot["report_inventory"]["top_20_stocks.csv"]["rows"], 1)

            output = Path(directory) / "snapshot.json"
            result = write_snapshot(root, output, "789", "abcdef", "schedule")
            self.assertTrue(output.is_file())
            self.assertGreater(result["bytes"], 0)

    def test_requires_scan_summary_even_if_fund_summary_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "reports"
            root.mkdir()
            (root / "fund_summary.json").write_text('{"fund_units_scanned": 15}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "required scan_summary.json is missing"):
                build_snapshot(root)

    def test_requires_existing_reports_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                build_snapshot(Path(directory) / "missing")


if __name__ == "__main__":
    unittest.main()
