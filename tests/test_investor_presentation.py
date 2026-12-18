import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from data.investor_presentation import (
    _score_technical_lookbacks, _score_trade_horizons,
    _score_multi_timeframe_structure, _horizon_score, _paragraph,
    _indicator_snapshot, _indicator_interpretation, _draw_candles, _render_dashboard,
    generate_investor_pack,
)
from data.price_patterns import analyze_price_patterns, detect_elliott_candidates


class InvestorPresentationTests(unittest.TestCase):
    def test_investor_pack_preserves_supplied_candidate_ranking(self):
        base = {
            "close": 1000, "score": 75, "signal_quality_score": 80,
            "signal_quality_label": "moderate_heuristic", "available_points": 80,
            "breakout_status": "no_confirmed_breakout",
            "reasons": ["قیمت نسبت به میانگین ۲۰ روزه"], "unavailable": [],
            "family_scores": {
                "trend": {"score": 80, "weight": 40, "components_available": 5, "components_total": 7},
                "momentum": {"score": 70, "weight": 25, "components_available": 4, "components_total": 5},
            },
            "price_patterns": {"elliott": [], "classical": []},
            "price_action": {"market_structure": {"trend": "bullish", "events": []}},
            "fibonacci": {"retracements": []}, "trade_plan": {},
        }
        candidates = [
            {**base, "symbol": "COMPOSITE_FIRST", "ins_code": "100", "rank": 1},
            {**base, "symbol": "COMPOSITE_SECOND", "ins_code": "200", "rank": 2},
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = generate_investor_pack(candidates, {}, directory)
            report_text = Path(result["paragraphs_file"]).read_text(encoding="utf-8")
            self.assertEqual(result["candidate_count"], 2)
            self.assertLess(report_text.index("COMPOSITE_FIRST"), report_text.index("COMPOSITE_SECOND"))
            self.assertEqual(result["charts_missing"], 2)
            self.assertEqual(result["charts_generated"], 0)
            self.assertIn("هشدار اعتبارسنجی", report_text)
            self.assertIn("پوشش واقعی مؤلفه‌ها", report_text)
            plans = pd.read_csv(result["trade_plans_file"])
            self.assertIn("score_coverage_pct", plans.columns)
            self.assertIn("core_family_coverage_passed", plans.columns)
            report = __import__("json").loads((Path(directory) / "investor_report.json").read_text(encoding="utf-8"))
            self.assertFalse(report["score_governance"]["entry_review_enabled"])
            plans = pd.read_csv(result["trade_plans_file"])
            self.assertFalse(bool(plans.iloc[0]["entry_review_eligible"]))

    def test_investor_report_discloses_horizon_plans_third_targets_and_canceled_rows(self):
        base = {
            "close": 1000, "score": 75, "signal_quality_score": 80,
            "signal_quality_label": "moderate_heuristic", "available_points": 80,
            "breakout_status": "no_confirmed_breakout",
            "reasons": ["روند صعودی"], "unavailable": [],
            "family_scores": {"trend": {"score": 80}, "momentum": {"score": 70}},
            "price_patterns": {"elliott": [], "classical": []},
            "price_action": {"market_structure": {"trend": "bullish", "events": []}},
            "fibonacci": {"retracements": []}, "trade_plan": {},
            "trade_plan_by_horizon": {
                "short_term_1_2w": {
                    "pullback_entry_low": 98, "pullback_entry_high": 99,
                    "pullback_stop_loss": 95, "pullback_target_1": 107,
                    "pullback_target_2": 111, "pullback_target_3": 115,
                    "breakout_trigger": 102, "breakout_retest_zone_low": 101,
                    "breakout_retest_zone_high": 103, "breakout_stop_loss": 97,
                    "breakout_target_1": 112, "breakout_target_2": 117,
                    "breakout_target_3": 122, "support_20": 94, "resistance_20": 104,
                },
                "medium_term_3_6m": {
                    "pullback_entry_low": 96, "pullback_entry_high": 98,
                    "pullback_stop_loss": 90, "pullback_target_1": 112,
                    "pullback_target_2": 120, "pullback_target_3": 128,
                    "breakout_trigger": 108, "breakout_retest_zone_low": 106,
                    "breakout_retest_zone_high": 109, "breakout_stop_loss": 98,
                    "breakout_target_1": 128, "breakout_target_2": 138,
                    "breakout_target_3": 148, "support_120": 85, "resistance_120": 110,
                },
            },
            "volume_audit_status": "verified",
            "volume_audit": {
                "source_rows": 20, "valid_rows": 17, "canceled_rows": 2,
                "unknown_status_rows": 1, "exact_duplicate_rows": 0,
                "valid_volume": 1000, "daily_volume": 1000, "ntran_collision_groups": 0,
                "difference": 0, "valid_volume_matches_daily": True, "volume_complete": True,
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            result = generate_investor_pack(
                [{**base, "symbol": "TEST", "ins_code": "123", "rank": 1}], {}, directory
            )
            report_text = Path(result["paragraphs_file"]).read_text(encoding="utf-8")
            self.assertIn("برنامه ۱ تا ۲ هفته", report_text)
            self.assertIn("برنامه ۳ تا ۶ ماه", report_text)
            self.assertIn("اهداف شکست 112/117/122", report_text)
            self.assertIn("پولبک در دسترس نیست", report_text)
            self.assertIn("ابطالی 2", report_text)
            plans = pd.read_csv(result["trade_plans_file"])
            self.assertIn("medium_term_plan", plans.columns)
            self.assertIn("canceled_rows", plans.columns)
            self.assertIn("ntran_collision_groups", plans.columns)
            self.assertIn("volume_complete", plans.columns)
            self.assertEqual(plans.iloc[0]["canceled_rows"], 2)
            self.assertEqual(plans.iloc[0]["ntran_collision_groups"], 0)

    def test_dashboard_reports_daily_weekly_monthly_ohlc_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            n = 420
            close = 100 + np.arange(n, dtype=float) * 0.1
            frame = pd.DataFrame({
                "open": close - 0.2,
                "high": close + 1.0,
                "low": close - 1.0,
                "close": close,
                "volume": np.full(n, 1000.0),
                "date": pd.bdate_range("2024-01-01", periods=n).strftime("%Y%m%d"),
            })
            result = _render_dashboard(
                frame, {"symbol": "TEST", "score": 70, "trade_plan": {}},
                Path(directory) / "dashboard.png", [],
            )
            self.assertEqual(result["timeframe_bars"]["daily_short"], 60)
            self.assertEqual(result["timeframe_bars"]["daily_medium"], 252)
            self.assertGreater(result["timeframe_bars"]["weekly"], 40)
            self.assertGreater(result["timeframe_bars"]["monthly"], 12)
            self.assertGreater(result["valid_ohlc_bars"]["weekly"], 40)
            self.assertGreater(result["valid_ohlc_bars"]["monthly"], 12)

    def test_candles_use_batched_collections_not_per_bar_patches(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        n = 180
        close = 100 + np.arange(n, dtype=float) * 0.1
        frame = pd.DataFrame({
            "open": close - 0.2,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "date": pd.bdate_range("2026-01-01", periods=n).strftime("%Y%m%d"),
        })
        fig, ax = plt.subplots()
        _draw_candles(ax, frame, "test", max_bars=180)
        self.assertEqual(len(ax.patches), 0)
        self.assertLessEqual(len(ax.collections), 2)
        plt.close(fig)

    def test_chart_lookbacks_are_separate_from_actual_trading_horizons(self):
        dates = pd.bdate_range("2001-01-01", periods=6500)
        close = 100 + np.arange(len(dates), dtype=float) * 0.1 + 5 * np.sin(np.arange(len(dates)) / 20)
        frame = pd.DataFrame({
            "date": dates.strftime("%Y%m%d").astype(int),
            "open": close * 0.999,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": np.full(len(dates), 100000.0),
        })
        rows = _score_technical_lookbacks(frame)
        self.assertEqual(
            [x["lookback"] for x in rows],
            ["1w", "1m", "3m", "6m", "1y", "3y", "5y", "10y", "15y", "20y"],
        )
        self.assertIsNotNone(next(x for x in rows if x["lookback"] == "20y")["score"])
        self.assertTrue(all(x.get("score") is None or 0 <= x["score"] <= 100 for x in rows))
        weekly = next(x for x in rows if x["lookback"] == "1w")
        monthly = next(x for x in rows if x["lookback"] == "1m")
        self.assertEqual(weekly["status"], "diagnostic")
        self.assertEqual(weekly["bars"], 5)
        self.assertEqual(weekly["sampling_interval"], "daily")
        self.assertEqual(monthly["bars"], 20)
        self.assertEqual(monthly["sampling_interval"], "daily")
        long_term = next(x for x in rows if x["lookback"] == "3y")
        self.assertEqual(long_term["sampling_interval"], "weekly")
        self.assertTrue(all(0 < x["score"] < 100 for x in rows if x.get("score") is not None))
        trade_rows = _score_trade_horizons(frame)
        self.assertEqual([x["trade_horizon"] for x in trade_rows],
                         ["short_term_1_2w", "medium_term_3_6m"])
        self.assertEqual([x["window_bars"] for x in trade_rows], [10, 120])
        self.assertTrue(all(x["status"] == "diagnostic" for x in trade_rows))
        mtf = _score_multi_timeframe_structure(frame)
        self.assertEqual(mtf["available_timeframes"], 3)
        self.assertIn(mtf["alignment"], {"aligned_bullish", "aligned_bearish", "mixed"})

    def test_extreme_trend_score_is_bounded_below_100(self):
        close = np.geomspace(10, 100000, 30)
        frame = pd.DataFrame({"close": close})
        score = _horizon_score(frame)["score"]
        self.assertGreater(score, 0)
        self.assertLess(score, 100)

    def test_investor_paragraph_explains_technical_and_quality_scores(self):
        candidate = {
            "symbol": "نمادآزمایشی", "close": 1000, "score": 75,
            "rank": 2, "signal_quality_score": 78.5,
            "signal_quality_label": "moderate_heuristic",
            "available_points": 80, "breakout_status": "no_confirmed_breakout",
            "reasons": ["قیمت نسبت به میانگین ۲۰ روزه", "شتاب MACD"],
            "unavailable": ["volume_expansion"],
            "family_scores": {
                "trend": {"score": 80, "weight": 40, "components_available": 5, "components_total": 7},
                "momentum": {"score": 70, "weight": 25, "components_available": 4, "components_total": 5},
                "participation": {"score": 40, "weight": 15, "components_available": 3, "components_total": 5},
                "trend_strength": {"score": 65, "weight": 20, "components_available": 1, "components_total": 1},
            },
            "indicator_snapshot": {"RSI_14": 58, "ADX_14": 28, "PLUS_DI_14": 25, "MINUS_DI_14": 15},
            "price_patterns": {"elliott": [], "classical": []},
            "price_action": {"market_structure": {"trend": "bullish", "events": []}},
            "fibonacci": {"retracements": []},
        }
        paragraph = _paragraph(
            candidate, [], [], {"score": 68, "alignment": "mixed"}
        )
        self.assertIn("دلایل مثبت ثبت‌شده", paragraph)
        self.assertIn("قیمت نسبت به میانگین ۲۰ روزه", paragraph)
        self.assertIn("مشارکت و حجم (40.0/۱۰۰)", paragraph)
        self.assertIn("پوشش داده ۲۵٪=20.0", paragraph)
        self.assertIn("هم‌گرایی خانواده‌ها ۱۵٪=11.2", paragraph)
        self.assertNotIn("1125.0", paragraph)
        self.assertIn("مؤلفه‌های فاقد داده: volume_expansion", paragraph)
        self.assertIn("RSI 58.0", paragraph)
        self.assertIn("احتمال موفقیت معامله نیست", paragraph)

    def test_report_recovers_missing_close_and_quality_and_embeds_chart(self):
        dates = pd.bdate_range("2026-01-01", periods=80)
        close = 100 + np.arange(80, dtype=float) * 0.25
        history = pd.DataFrame({
            "date": dates.strftime("%Y%m%d").astype(int),
            "open": close - 0.2, "high": close + 1.0,
            "low": close - 1.0, "close": close,
            "volume": np.full(80, 100000.0),
        })
        candidate = {
            "symbol": "TEST", "ins_code": "123", "close": None,
            "score": 80.0, "signal_quality_score": None,
            "signal_quality_label": "unavailable",
            "available_points": 100,
            "family_scores": {
                "trend": {"score": 80},
                "momentum": {"score": 70},
                "participation": {"score": 65},
                "trend_strength": {"score": 75},
            },
            "reasons": ["روند صعودی"], "unavailable": [],
            "breakout_status": "no_confirmed_breakout",
            "price_patterns": {"elliott": [], "classical": []},
            "price_action": {"market_structure": {"trend": "bullish", "events": []}},
            "fibonacci": {"retracements": []},
            "trade_plan": {},
        }
        with tempfile.TemporaryDirectory() as directory:
            result = generate_investor_pack([candidate], {"123": history}, directory)
            report = Path(result["paragraphs_file"]).read_text(encoding="utf-8")
            self.assertIn("با قیمت پایانی آخرین روز کامل 120", report)
            self.assertIn("امتیاز کیفیت سیگنال **88.0 از ۱۰۰**", report)
            self.assertIn("![نمودار چندبازه‌ای TEST](investor_charts/123.png)", report)
            self.assertEqual(result["charts_validated"], 1)
            self.assertEqual(result["charts_missing"], 0)

    def test_investor_paragraph_never_forces_elliott_count(self):
        candidate = {
            "symbol": "نمادآزمایشی", "close": 1000, "score": 75,
            "price_patterns": {"elliott": [], "classical": []},
            "price_action": {"market_structure": {"trend": "bullish", "events": []}},
            "fibonacci": {"retracements": []},
            "trade_plan": {"breakout_retest_zone_low": 990, "breakout_retest_zone_high": 1010, "breakout_trigger": 1020, "breakout_stop_loss": 970, "breakout_target_1_zone_low": 1060, "breakout_target_1_zone_high": 1070, "breakout_target_2_zone_low": 1100, "breakout_target_2_zone_high": 1110, "breakout_reward_risk_target_1": 2.0, "breakout_reward_risk_target_2": 3.0, "support_20": 950, "resistance_20": 1050, "atr_14": 20, "pullback_entry_status": "available"},
        }
        paragraph = _paragraph(
            candidate,
            [{"lookback": "20y", "sampling_interval": "monthly", "score": None}],
            [{"label": "کوتاه‌مدت (۱ تا ۲ هفته)", "score": 65},
             {"label": "میان‌مدت (۳ تا ۶ ماه)", "score": 70}],
            {"score": 68, "alignment": "mixed"},
        )
        self.assertIn("شمارش موج ایمپالس معتبر شناسایی نشده", paragraph)
        self.assertIn("20y=داده ناکافی", paragraph)
        self.assertIn("کوتاه‌مدت (۱ تا ۲ هفته)=65.0/۱۰۰", paragraph)
        self.assertIn("پنجره‌های بررسی نمودار", paragraph)
        self.assertIn("هم‌جهتی mixed", paragraph)
        self.assertIn("حمایت ۲۰جلسه‌ای", paragraph)
        self.assertIn("ریسک یک‌درصدی", paragraph)
        self.assertIn("سناریوی صعودی", paragraph)
        self.assertIn("سناریوی نزولی", paragraph)



    def test_all_successfully_tested_indicator_families_are_exported(self):
        from data.indicators import calculate_indicators
        n = 180
        close = 100 + np.arange(n, dtype=float) * 0.2 + 3 * np.sin(np.arange(n) / 5)
        history = pd.DataFrame({
            "close": close, "high": close + 1.5, "low": close - 1.5,
            "volume": np.full(n, 100000.0),
        })
        values = calculate_indicators(history)
        snapshot = _indicator_snapshot(values)
        expected = {
            "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW", "SUPERTREND",
            "SUPERTREND_DIRECTION", "SAR", "SAR_DIRECTION", "STOCH_K",
            "STOCH_D", "CCI_20", "MFI_14", "CMF_20", "OBV",
            "OBV_EMA_20", "ANCHORED_VWAP_60L", "AD_LINE", "AD_LINE_EMA_20",
            "RELATIVE_VOLUME_20", "BB_WIDTH", "KELTNER_UPPER", "KELTNER_LOWER",
            "BB_KC_SQUEEZE", "PULLBACK_QUALITY", "BB_WIDTH_PERCENTILE_120",
            "WILLIAMS_R", "ROC_12", "DONCHIAN_UPPER_20", "FAILED_UPSIDE_BREAKOUT",
        }
        self.assertTrue(expected.issubset(snapshot.keys()))
        text = _indicator_interpretation(snapshot, float(close[-1]))
        self.assertIn("RSI", text)
        self.assertIn("سوپرترند", text)
        self.assertIn("CMF", text)

    def test_elliott_abc_correction_is_reported_only_after_b_pivot_reclaim(self):
        history = pd.DataFrame({"close": np.full(100, 115.0)})
        pivots = [
            {"index": 10, "kind": "L", "price": 80.0},
            {"index": 20, "kind": "H", "price": 120.0},
            {"index": 30, "kind": "L", "price": 100.0},
            {"index": 40, "kind": "H", "price": 112.0},
            {"index": 50, "kind": "L", "price": 86.0},
        ]
        found = detect_elliott_candidates(history, pivots)
        abc = [x for x in found if x["name"] == "bullish_elliott_abc_correction"]
        self.assertEqual(len(abc), 1)
        self.assertEqual(abc[0]["status"], "confirmed_candidate")
        self.assertEqual(abc[0]["trigger"], 112.0)
        self.assertEqual(abc[0]["invalidation"], 86.0)

    def test_elliott_diagnostics_are_explicit_when_no_count_exists(self):
        n = 120
        close = np.linspace(100, 150, n)
        frame = pd.DataFrame({
            "open": close, "high": close + 1, "low": close - 1, "close": close
        })
        result = analyze_price_patterns(frame)
        self.assertIn("elliott_diagnostics", result)
        self.assertIn(result["elliott_diagnostics"]["status"], {
            "candidate_found", "no_valid_recent_impulse_count"
        })


    def test_trade_plan_csv_uses_horizon_levels_not_legacy_shared_plan(self):
        dates = pd.bdate_range("2026-01-01", periods=80)
        close = 100 + np.arange(80, dtype=float) * 0.1
        history = pd.DataFrame({
            "date": dates.strftime("%Y%m%d").astype(int),
            "open": close - 0.2, "high": close + 1.0,
            "low": close - 1.0, "close": close,
            "volume": np.full(80, 100000.0),
        })
        candidate = {
            "symbol": "TEST", "ins_code": "123", "rank": 1,
            "close": float(close[-1]), "score": 75,
            "signal_quality_score": 70, "signal_quality_label": "moderate_heuristic",
            "available_points": 80, "reasons": [], "unavailable": [],
            "trade_plan": {
                "breakout_retest_zone_low": 50, "breakout_retest_zone_high": 55,
                "breakout_stop_loss": 40, "breakout_target_3": 70,
                "support_20": 45, "resistance_20": 60,
            },
            "trade_plan_by_horizon": {
                "short_term_1_2w": {
                    "breakout_status": "confirmed_close_required",
                    "breakout_trigger": 110, "breakout_retest_zone_low": 108,
                    "breakout_retest_zone_high": 112, "breakout_stop_loss": 100,
                    "breakout_target_1": 130, "breakout_target_2": 140,
                    "breakout_target_3": 150, "breakout_target_1_zone_low": 128,
                    "breakout_target_1_zone_high": 132, "breakout_target_2_zone_low": 138,
                    "breakout_target_2_zone_high": 142, "breakout_reward_risk_target_1": 2,
                    "breakout_reward_risk_target_2": 3, "breakout_reward_risk_target_3": 4,
                    "pullback_entry_status": "wait_for_deeper_pullback",
                    "support_20": 90, "resistance_20": 105, "atr_14": 5,
                },
                "medium_term_3_6m": {
                    "breakout_status": "confirmed_close_required",
                    "breakout_trigger": 120, "breakout_retest_zone_low": 118,
                    "breakout_retest_zone_high": 122, "breakout_stop_loss": 110,
                    "breakout_target_1": 140, "breakout_target_2": 150,
                    "breakout_target_3": 160, "support_120": 80, "resistance_120": 115,
                    "pullback_entry_status": "unavailable",
                },
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            result = generate_investor_pack([candidate], {"123": history}, directory)
            plans = pd.read_csv(result["trade_plans_file"])
        self.assertEqual(plans.iloc[0]["entry_low"], 108)
        self.assertEqual(plans.iloc[0]["stop_loss"], 100)
        self.assertEqual(plans.iloc[0]["target3"], 150)
        self.assertEqual(plans.iloc[0]["support20"], 90)
        self.assertEqual(plans.iloc[0]["support120"], 80)
        self.assertEqual(plans.iloc[0]["breakout_status"], "confirmed_close_required")



if __name__ == "__main__":
    unittest.main()
