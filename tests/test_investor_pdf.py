import csv
import json
import tempfile
import unittest
from pathlib import Path

from data.investor_pdf import _signal_quality_label, generate_investor_pdf


class InvestorPdfTests(unittest.TestCase):
    def test_quality_label_falls_back_to_score_when_csv_label_is_missing(self):
        self.assertEqual(_signal_quality_label({"signal_quality_score": "88.84"}), "بالا*")
        self.assertEqual(_signal_quality_label({"signal_quality_score": "70"}), "متوسط*")
        self.assertEqual(_signal_quality_label({"signal_quality_score": "50"}), "پایین*")

    def test_explicit_quality_label_takes_precedence(self):
        self.assertEqual(
            _signal_quality_label({"signal_quality_score": "50", "signal_quality_label": "high_heuristic"}),
            "بالا*",
        )

    def test_invalid_quality_score_is_not_available(self):
        self.assertEqual(_signal_quality_label({"signal_quality_score": "nan"}), "ناموجود")
    def test_generates_pdf_with_card_and_trade_plan(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "investor_report.json").write_text(json.dumps({
                "paragraphs": ["**TEST** با قیمت پایانی ۱۰۰۰ و امتیاز تکنیکال ۷۵."],
                "charts": [],
            }, ensure_ascii=False), encoding="utf-8")
            with (root / "investor_trade_plans.csv").open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "symbol", "close", "technical_score", "signal_quality_score",
                    "overall_entry_decision", "buy_now", "pullback_entry_status",
                    "breakout_status", "entry_low", "entry_high", "stop_loss",
                    "target1_low", "target2_low", "target3", "support20",
                    "resistance20", "support120", "resistance120",
                    "volume_audit_status", "canceled_rows", "unknown_status_rows",
                ])
                writer.writeheader()
                writer.writerow({
                    "symbol": "TEST", "close": "1000", "technical_score": "75",
                    "signal_quality_score": "70", "overall_entry_decision": "wait",
                    "buy_now": "False", "pullback_entry_status": "wait",
                    "breakout_status": "wait", "volume_audit_status": "verified",
                })
            result = generate_investor_pdf(root)
            output = Path(result["pdf_file"])
            self.assertTrue(output.exists())
            self.assertGreater(output.stat().st_size, 1000)
            self.assertEqual(output.read_bytes()[:4], b"%PDF")
            self.assertEqual(result["candidate_cards"], 1)


if __name__ == "__main__":
    unittest.main()
