import json
import tempfile
import unittest

import pandas as pd

from data.candidate_lists import build_candidate_lists, _valid_trade_plan, _valid_horizon_plans
from data.investor_presentation import _live_quote_context


class CandidateListNestedEvidenceTests(unittest.TestCase):
    def test_json_encoded_technical_evidence_survives_candidate_export(self):
        family_scores = {
            "trend": {"weight": 40, "available": True, "score": 85.5, "components_available": 7, "components_total": 7},
            "momentum": {"weight": 25, "available": True, "score": 66.0, "components_available": 5, "components_total": 5},
            "participation": {"weight": 15, "available": True, "score": 91.0, "components_available": 4, "components_total": 5},
            "trend_strength": {"weight": 20, "available": True, "score": 90.0, "components_available": 1, "components_total": 1},
        }
        technical_components = {"close_above_sma20": 1.0, "macd_hist_positive": 0.9}
        reasons = ["روند صعودی", "تأیید مومنتوم"]
        price_patterns = {"classical": [{"name": "triangle", "status": "forming"}], "elliott": []}
        price_action = {"market_structure": {"trend": "bullish", "events": []}}
        fibonacci = {"retracements": [{"ratio": 0.618, "level": 1234}]}
        divergences = {"signals": []}
        advanced = {"risk": {"atr_pct": 2.5}}
        money_flow = {"status": "available", "cmf": 0.25}
        volume_audit = {"source_rows": 20, "valid_rows": 18, "canceled_rows": 2, "ntran_collision_groups": 0}
        horizon_plans = {"short_term_1_2w": {"support_20": 100}, "medium_term_3_6m": {"support_120": 80}}

        row = {
            "symbol": "TEST", "ins_code": "123", "close": 4540,
            "score": 82, "composite_score": 86, "composite_coverage_pct": 90,
            "available_points": 100, "rating": "strong",
            "signal_quality_score": 90, "signal_quality_label": "high_heuristic",
            "family_scores": json.dumps(family_scores),
            "technical_components": json.dumps(technical_components),
            "reasons": json.dumps(reasons, ensure_ascii=False),
            "unavailable": json.dumps([], ensure_ascii=False),
            "price_patterns": json.dumps(price_patterns),
            "price_action": json.dumps(price_action),
            "fibonacci": json.dumps(fibonacci),
            "divergences": json.dumps(divergences),
            "advanced_analysis": json.dumps(advanced),
            "money_flow": json.dumps(money_flow),
            "volume_audit": json.dumps(volume_audit),
            "trade_plan_by_horizon": json.dumps(horizon_plans),
            "volume_audit_status": "verified",
            "history_quality_status": "verified",
            "history_records": 200,
            "date": 20261209,
            "live_quote_status": "valid",
            "live_last": 4670.0,
            "live_close": 4670.0,
            "live_quote_date": 20261212,
            "live_quote_time": 122938,
            "live_quote_session_mode": "current_session_intraday",
            "live_market_state": "مجاز",
            "live_quote_source": "GetClosingPriceInfo",
        }
        with tempfile.TemporaryDirectory() as directory:
            result = build_candidate_lists(pd.DataFrame([row]), directory)
        candidate = result["lists"]["top_20_stocks"][0]
        self.assertEqual(candidate["family_scores"]["trend"]["score"], 85.5)
        self.assertEqual(candidate["technical_components"]["macd_hist_positive"], 0.9)
        self.assertEqual(candidate["reasons"], reasons)
        self.assertEqual(candidate["price_patterns"]["classical"][0]["name"], "triangle")
        self.assertEqual(candidate["price_action"]["market_structure"]["trend"], "bullish")
        self.assertEqual(candidate["fibonacci"]["retracements"][0]["level"], 1234)
        self.assertEqual(candidate["advanced_analysis"]["risk"]["atr_pct"], 2.5)
        self.assertEqual(candidate["money_flow"]["cmf"], 0.25)
        self.assertEqual(candidate["volume_audit"]["canceled_rows"], 2)
        self.assertEqual(candidate["trade_plan_by_horizon"]["medium_term_3_6m"]["support_120"], 80)
        self.assertEqual(candidate["live_quote_status"], "valid")
        self.assertEqual(candidate["live_last"], 4670.0)
        self.assertEqual(candidate["live_quote_date"], 20261212)
        quote_context = _live_quote_context(candidate)
        self.assertIn("4,670", quote_context["summary"])
        self.assertIn("+2.86٪", quote_context["summary"])
        self.assertIn("2026-12-12", quote_context["summary"])
        self.assertEqual(quote_context["plan_freshness_status"], "requires_recalculation")


    def test_entry_review_requires_coherent_breakout_and_both_horizons(self):
        def plan(lookback):
            return {
                "entry_reference": 100,
                "breakout_trigger": 110,
                "breakout_retest_zone_low": 108,
                "breakout_retest_zone_high": 112,
                "breakout_stop_loss": 100,
                "breakout_target_1": 130,
                "breakout_target_2": 140,
                "breakout_target_3": 150,
                f"support_{lookback}": 90,
                f"resistance_{lookback}": 105,
            }
        self.assertTrue(_valid_trade_plan(plan(20), 20))
        self.assertTrue(_valid_trade_plan(plan(120), 120))
        self.assertTrue(_valid_horizon_plans({
            "short_term_1_2w": plan(20),
            "medium_term_3_6m": plan(120),
        }))
        self.assertFalse(_valid_horizon_plans({
            "short_term_1_2w": plan(20),
            "medium_term_3_6m": None,
        }))
        inconsistent = plan(20)
        inconsistent["breakout_stop_loss"] = 115
        self.assertFalse(_valid_trade_plan(inconsistent, 20))
        no_headroom = plan(20)
        no_headroom["resistance_20"] = 100.2
        no_headroom["breakout_trigger"] = 105
        self.assertFalse(_valid_trade_plan(no_headroom, 20))


    def test_candidate_order_uses_technical_score_and_entry_review_is_disabled(self):
        rows = [
            {
                "symbol": "COMPOSITE_HIGH", "ins_code": "1", "score": 61,
                "composite_score": 99, "composite_coverage_pct": 100,
                "available_points": 100, "rating": "strong",
                "volume_audit_status": "verified", "history_quality_status": "verified",
                "history_records": 250,
            },
            {
                "symbol": "TECHNICAL_HIGH", "ins_code": "2", "score": 88,
                "composite_score": 55, "composite_coverage_pct": 80,
                "available_points": 90, "rating": "strong",
                "volume_audit_status": "verified", "history_quality_status": "verified",
                "history_records": 250,
            },
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = build_candidate_lists(pd.DataFrame(rows), directory)
        top = result["lists"]["top_20_stocks"]
        self.assertEqual(top[0]["symbol"], "TECHNICAL_HIGH")
        self.assertEqual(top[0]["composite_score"], 55)
        self.assertEqual(result["lists"]["ready_for_entry_review_10"], [])
        self.assertFalse(result["score_governance"]["entry_review_enabled"])


if __name__ == "__main__":
    unittest.main()
