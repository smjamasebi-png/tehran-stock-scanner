import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import generate_investor_report as report_module


class InvestorReportCompletenessTests(unittest.TestCase):
    def _write_summary(self, root):
        (root / "scan_summary.json").write_text(json.dumps({
            "candidate_lists": {
                "lists": {
                    "top_20_stocks": [
                        {"symbol": "TEST", "ins_code": "123", "rank": 1}
                    ]
                }
            }
        }), encoding="utf-8")

    def _complete_pack(self):
        return {
            "candidate_count": 1,
            "charts_expected": 1,
            "charts_generated": 1,
            "charts_validated": 1,
            "charts_missing": 0,
            "charts_failed": 0,
        }

    def _complete_pdf(self, rtl_shaping=True):
        return {
            "pdf_exists": True,
            "pdf_size_bytes": 4096,
            "candidate_cards": 1,
            "rtl_shaping": rtl_shaping,
            "font": "PersianSans" if rtl_shaping else "Helvetica",
        }

    def test_report_success_requires_complete_history_charts_and_rtl_pdf(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_summary(root)
            history = pd.DataFrame({"close": [100.0] * 130})
            with (
                patch.object(report_module, "prepare_valid_history", return_value=(history, {"status": "valid"})),
                patch.object(report_module, "calculate_indicators", side_effect=lambda frame: frame),
                patch.object(report_module, "generate_investor_pack", return_value=self._complete_pack()),
                patch.object(report_module, "generate_investor_pdf", return_value=self._complete_pdf()),
            ):
                result = report_module.generate_report(
                    root,
                    history_fetcher=lambda *args, **kwargs: object(),
                )
            self.assertEqual(result["status"], "success")
            self.assertTrue(result["report_complete"])
            self.assertEqual(result["history_coverage_pct"], 100.0)
            self.assertEqual(result["charts_validated"], 1)
            self.assertTrue(result["pdf_rtl_shaping"])

    def test_pdf_with_missing_history_is_partial_and_cannot_be_published(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_summary(root)

            def fail_history(*args, **kwargs):
                raise TimeoutError("source unavailable")

            partial_pack = {
                "candidate_count": 1,
                "charts_expected": 1,
                "charts_generated": 0,
                "charts_validated": 0,
                "charts_missing": 1,
                "charts_failed": 0,
            }
            with (
                patch.object(report_module, "generate_investor_pack", return_value=partial_pack),
                patch.object(report_module, "generate_investor_pdf", return_value=self._complete_pdf()),
            ):
                with self.assertRaisesRegex(RuntimeError, "Investor report is incomplete"):
                    report_module.generate_report(root, history_fetcher=fail_history)

            result = json.loads((root / "investor_report_job.json").read_text(encoding="utf-8"))
            self.assertEqual(result["status"], "partial")
            self.assertFalse(result["report_complete"])
            self.assertEqual(result["histories_recovered"], 0)
            self.assertEqual(result["history_coverage_pct"], 0.0)
            self.assertEqual(result["charts_missing"], 1)
            self.assertEqual(len(result["history_errors"]), 1)

    def test_pdf_without_persian_rtl_shaping_is_not_success(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self._write_summary(root)
            history = pd.DataFrame({"close": [100.0] * 130})
            with (
                patch.object(report_module, "prepare_valid_history", return_value=(history, {"status": "valid"})),
                patch.object(report_module, "calculate_indicators", side_effect=lambda frame: frame),
                patch.object(report_module, "generate_investor_pack", return_value=self._complete_pack()),
                patch.object(report_module, "generate_investor_pdf", return_value=self._complete_pdf(rtl_shaping=False)),
            ):
                with self.assertRaisesRegex(RuntimeError, "rtl_shaping=False"):
                    report_module.generate_report(
                        root,
                        history_fetcher=lambda *args, **kwargs: object(),
                    )

            result = json.loads((root / "investor_report_job.json").read_text(encoding="utf-8"))
            self.assertEqual(result["status"], "partial")
            self.assertFalse(result["pdf_rtl_shaping"])


if __name__ == "__main__":
    unittest.main()
