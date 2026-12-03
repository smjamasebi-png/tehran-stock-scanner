import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import scanner


class RightsPipelineTests(unittest.TestCase):
    def test_rights_are_scored_in_isolation_and_blocked_for_execution(self):
        rows = pd.DataFrame([
            {"symbol": "نمادح", "ins_code": "101"},
            {"symbol": "نمادط", "ins_code": "202"},
        ])
        received_events = {}
        def fake_analyze(row, benchmark_histories=None, corporate_action_events=None):
            received_events[row["ins_code"]] = corporate_action_events
            return {
                "symbol": row["symbol"],
                "ins_code": row["ins_code"],
                "score": 88,
                "rating": "strong",
                "signal_quality_score": 80,
                "trade_plan": {"entry_reference": 100, "stop_loss_reference": 90},
                "_score_without_volume": {
                    "score": 75, "rating": "watch", "points": 6,
                    "available_points": 8, "reasons": ["volume excluded"],
                    "unavailable": [], "signal_quality_score": 70,
                    "signal_quality_label": "diagnostic",
                    "breakout_status": "unavailable",
                },
                "_indicators": None,
                "_horizon_history": None,
            }
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(scanner, "REPORT_DIR", Path(temp_dir)), \
                 patch.object(scanner, "analyze_symbol", side_effect=fake_analyze), \
                 patch.object(scanner, "_write_scan_progress"):
                result = scanner.scan_rights_universe(
                    rows, corporate_action_events={"101": {"event": "A"}, "202": {"event": "B"}}
                )
                self.assertEqual(received_events, {"101": {"event": "A"}, "202": {"event": "B"}})
                self.assertEqual(len(result), 2)
                self.assertTrue((result["rating"] == "rights_diagnostic_only").all())
                self.assertTrue((result["technical_rating"] == "watch").all())
                self.assertTrue((result["execution_eligibility"] ==
                                 "blocked_pending_rights_liquidity_and_trade_audit").all())
                self.assertTrue((result["volume_rule_included"] == False).all())
                self.assertTrue((result["volume_audit_status"] ==
                                 "not_audited_rights_specific").all())
                self.assertTrue((Path(temp_dir) / "rights_all_scores.csv").exists())
                self.assertTrue((Path(temp_dir) / "rights_candidates.csv").exists())
                self.assertTrue((Path(temp_dir) / "rights_summary.json").exists())

    def test_empty_rights_universe_writes_empty_separate_reports(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(scanner, "REPORT_DIR", Path(temp_dir)):
                result = scanner.scan_rights_universe(pd.DataFrame())
                self.assertTrue(result.empty)
                self.assertTrue((Path(temp_dir) / "rights_summary.json").exists())


if __name__ == "__main__":
    unittest.main()
