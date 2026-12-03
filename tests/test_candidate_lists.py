import json
import tempfile
import unittest

import pandas as pd

from data.candidate_lists import build_candidate_lists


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
            "symbol": "TEST", "ins_code": "123", "close": 1500,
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


if __name__ == "__main__":
    unittest.main()
