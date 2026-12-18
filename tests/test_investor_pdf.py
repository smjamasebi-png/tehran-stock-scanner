import csv
import json
import tempfile
import unittest
from pathlib import Path

from data.investor_pdf import (
    _display_status, _live_quote_rows, _signal_quality_label,
    _translate_status_tokens, generate_investor_pdf,
)


class InvestorPdfTests(unittest.TestCase):
    def test_machine_statuses_are_localized_for_persian_report(self):
        self.assertEqual(_display_status("unverified"), "راستی‌آزمایی‌نشده")
        self.assertEqual(_display_status("wait_for_deeper_pullback"), "انتظار برای پولبک عمیق‌تر")
        self.assertEqual(_display_status("False"), "خیر")
        self.assertEqual(
            _translate_status_tokens("wait_for_deeper_pullback; close_above_resistance_needs_retest"),
            "انتظار برای پولبک عمیق‌تر; عبور از مقاومت؛ نیازمند تثبیت و بازآزمایی",
        )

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

    def test_live_quote_is_separate_and_stale_daily_levels_are_flagged(self):
        rows = _live_quote_rows({
            "live_quote_status": "valid",
            "daily_history_date": "20261209",
            "live_last": "4670",
            "live_close": "4670",
            "live_quote_date": "20261212",
            "live_quote_time": "121824",
            "live_quote_session_mode": "current_session_intraday",
            "live_price_change_pct": "2.86",
            "plan_freshness_status": "requires_recalculation",
            "plan_freshness_note": "سطوح قدیمی‌اند و باید دوباره محاسبه شوند.",
        })
        self.assertIn(("آخرین معامله زنده", "4,670"), rows)
        self.assertIn(("قیمت پایانی جاری (در حال تشکیل)", "4,670"), rows)
        self.assertIn(("تاریخ/زمان قیمت زنده", "2026-12-12 12:18:24"), rows)
        self.assertIn(("تغییر آخرین معامله نسبت به پایانی روزانه", "+2.86٪"), rows)
        self.assertTrue(any(label == "اعتبار سطوح ورود/حدضرر/اهداف" for label, _ in rows))

    def test_generates_pdf_with_card_and_trade_plan(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "investor_report.json").write_text(json.dumps({
                "paragraphs": ["**TEST** با قیمت پایانی ۱۰۰۰ و امتیاز تکنیکال ۷۵."],
                "charts": [],
            }, ensure_ascii=False), encoding="utf-8")
            with (root / "investor_trade_plans.csv").open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "symbol", "close", "technical_score", "score_coverage_pct",
                    "minimum_score_coverage_pct", "core_family_coverage_passed", "signal_quality_score",
                    "overall_entry_decision", "buy_now", "pullback_entry_status",
                    "breakout_status", "entry_low", "entry_high", "stop_loss",
                    "target1_low", "target2_low", "target3", "support20",
                    "resistance20", "support120", "resistance120",
                    "volume_audit_status", "canceled_rows", "unknown_status_rows",
                ])
                writer.writeheader()
                writer.writerow({
                    "symbol": "TEST", "close": "1000", "technical_score": "75",
                    "score_coverage_pct": "92", "minimum_score_coverage_pct": "70",
                    "core_family_coverage_passed": "True", "signal_quality_score": "70", "overall_entry_decision": "wait",
                    "buy_now": "False", "pullback_entry_status": "wait",
                    "breakout_status": "wait", "volume_audit_status": "verified",
                })
            result = generate_investor_pdf(root)
            output = Path(result["pdf_file"])
            self.assertTrue(output.exists())
            self.assertGreater(output.stat().st_size, 1000)
            self.assertEqual(output.read_bytes()[:4], b"%PDF")
            self.assertEqual(result["candidate_cards"], 1)



    def test_real_pdf_embeds_existing_chart_and_reports_rtl_support(self):
        from PIL import Image as PILImage

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            chart = root / "test-chart.png"
            PILImage.new("RGB", (320, 180), "white").save(chart)
            (root / "investor_report.json").write_text(json.dumps({
                "score_governance": {"entry_review_enabled": False},
                "paragraphs": ["**TEST** — گزارش آزمایشی فارسی برای کنترل PDF."],
                "charts": [{"symbol": "TEST", "path": chart.name}],
            }, ensure_ascii=False), encoding="utf-8")

            result = generate_investor_pdf(root)
            output = root / "investor_mobile_report.pdf"
            self.assertTrue(result["pdf_exists"])
            self.assertGreater(result["pdf_size_bytes"], 1000)
            self.assertTrue(output.read_bytes().startswith(b"%PDF-"))
            self.assertEqual(result["candidate_cards"], 1)
            self.assertEqual(result["font"], "PersianSans")
            self.assertTrue(result["rtl_shaping"])

    def test_real_pdf_handles_missing_chart_without_crashing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "investor_report.json").write_text(json.dumps({
                "score_governance": {"entry_review_enabled": False},
                "paragraphs": ["**TEST** — نمودار در این آزمون موجود نیست."],
                "charts": [],
            }, ensure_ascii=False), encoding="utf-8")

            result = generate_investor_pdf(root)
            output = root / "investor_mobile_report.pdf"
            self.assertTrue(result["pdf_exists"])
            self.assertGreater(result["pdf_size_bytes"], 1000)
            self.assertTrue(output.read_bytes().startswith(b"%PDF-"))
            self.assertEqual(result["candidate_cards"], 1)
            self.assertTrue(result["rtl_shaping"])

if __name__ == "__main__":
    unittest.main()
