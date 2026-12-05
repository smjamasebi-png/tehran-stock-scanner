import tempfile
import unittest

import numpy as np
import pandas as pd

from data.trade_horizon_ranking import HORIZONS, build_trade_horizon_rankings, score_horizon


def history(length=140, drift=0.4):
    x = np.arange(length, dtype=float)
    close = 100 + drift * x + 2 * np.sin(x / 4)
    return pd.DataFrame({
        "date": 14000101 + x.astype(int),
        "close": close,
        "high": close + 1.5,
        "low": close - 1.5,
        "volume": 100000 + (x % 9) * 5000,
    })


class TradeHorizonRankingTests(unittest.TestCase):
    def test_short_and_medium_horizons_use_different_windows(self):
        frame = history(140)
        short = score_horizon(frame, HORIZONS[0])
        medium = score_horizon(frame, HORIZONS[1])
        self.assertEqual(short["window_bars"], 10)
        self.assertEqual(medium["window_bars"], 120)
        self.assertIsNotNone(short["score"])
        self.assertIsNotNone(medium["score"])

    def test_medium_horizon_requires_sufficient_history(self):
        result = score_horizon(history(45), HORIZONS[1])
        self.assertEqual(result["status"], "insufficient_history")
        self.assertIsNone(result["score"])

    def test_rankings_are_independent_and_preserve_trade_plan_caveat(self):
        strong = history(140, drift=0.8)
        weak = history(140, drift=-0.2)
        candidates = pd.DataFrame([
            {"symbol": "STRONG", "ins_code": "1", "score": 70,
             "composite_score": 68, "signal_quality_score": 65, "close": strong.close.iloc[-1],
             "volume_audit_status": "not_audited_volume_rule_excluded",
             "trade_plan": {"pullback_entry_status": "wait_for_deeper_pullback",
                            "entry_reference": float(strong.close.iloc[-1])},
             "trade_plan_by_horizon": {
                 "short_term_1_2w": {"pullback_entry_status": "available", "support_20": 95},
                 "medium_term_3_6m": {"pullback_entry_status": "available", "support_120": 80},
             }},
            {"symbol": "WEAK", "ins_code": "2", "score": 60,
             "composite_score": 55, "signal_quality_score": 52, "close": weak.close.iloc[-1],
             "volume_audit_status": "verified",
             "trade_plan": None},
        ])
        with tempfile.TemporaryDirectory() as folder:
            result = build_trade_horizon_rankings(
                candidates, {"1": strong, "2": weak}, folder, top_n=2
            )
            short = result["rankings"]["short_term_1_2w"]["candidates"]
            medium = result["rankings"]["medium_term_3_6m"]["candidates"]
            self.assertEqual(short[0]["symbol"], "STRONG")
            self.assertEqual(medium[0]["symbol"], "STRONG")
            self.assertEqual(short[0]["trade_plan_status"], "available")
            self.assertEqual(short[0]["pullback_entry_status"], "available")
            self.assertEqual(short[0]["breakout_status"], "unavailable")
            self.assertEqual(short[0]["trade_plan_basis"], "horizon_specific_20_or_120_session_support_resistance")
            self.assertIn('"support_20": 95', short[0]["trade_plan_json"])
            self.assertEqual(medium[0]["trade_plan_basis"], "horizon_specific_20_or_120_session_support_resistance")
            self.assertIn('"support_120": 80', medium[0]["trade_plan_json"])
            self.assertIn("uncalibrated_diagnostic_not_probability", short[0]["calibration"])
            self.assertTrue(pd.isna(short[0]["volume_score"]))
            self.assertEqual(short[0]["volume_evidence_status"], "excluded_unverified_or_unavailable")
            weak_rank = next(row for row in short if row["symbol"] == "WEAK")
            self.assertIsNotNone(weak_rank["volume_score"])
            self.assertEqual(weak_rank["volume_evidence_status"], "included_verified")
            self.assertFalse(weak_rank["volume_contribution_applied_to_rank"])
            expected_price_only = score_horizon(weak, HORIZONS[0], include_volume=False)
            self.assertEqual(weak_rank["horizon_score"], expected_price_only["score"])

    def test_audit_status_cannot_change_horizon_rank_order(self):
        strong = history(140, drift=0.8)
        weak = history(140, drift=-0.2)
        candidates = pd.DataFrame([
            {"symbol": "STRONG", "ins_code": "1", "score": 70,
             "volume_audit_status": "verified"},
            {"symbol": "WEAK", "ins_code": "2", "score": 60,
             "volume_audit_status": "not_audited_volume_rule_excluded"},
        ])
        with tempfile.TemporaryDirectory() as first_dir, tempfile.TemporaryDirectory() as second_dir:
            first = build_trade_horizon_rankings(
                candidates, {"1": strong, "2": weak}, first_dir, top_n=2
            )
            candidates.loc[0, "volume_audit_status"] = "not_audited_volume_rule_excluded"
            candidates.loc[1, "volume_audit_status"] = "verified"
            second = build_trade_horizon_rankings(
                candidates, {"1": strong, "2": weak}, second_dir, top_n=2
            )
        first_order = [row["symbol"] for row in first["rankings"]["short_term_1_2w"]["candidates"]]
        second_order = [row["symbol"] for row in second["rankings"]["short_term_1_2w"]["candidates"]]
        self.assertEqual(first_order, second_order)
        first_rows = {row["symbol"]: row for row in first["rankings"]["short_term_1_2w"]["candidates"]}
        second_rows = {row["symbol"]: row for row in second["rankings"]["short_term_1_2w"]["candidates"]}
        self.assertEqual(first_rows["STRONG"]["horizon_score"], second_rows["STRONG"]["horizon_score"])
        self.assertNotEqual(
            first_rows["STRONG"]["volume_evidence_status"],
            second_rows["STRONG"]["volume_evidence_status"],
        )

    def test_unverified_volume_is_excluded_from_horizon_score(self):
        frame = history(140)
        with_volume = score_horizon(frame, HORIZONS[1], include_volume=True)
        without_volume = score_horizon(frame, HORIZONS[1], include_volume=False)
        no_volume_frame = score_horizon(frame.drop(columns=["volume"]), HORIZONS[1])
        self.assertEqual(without_volume["score"], no_volume_frame["score"])
        self.assertEqual(without_volume["coverage_pct"], 90.0)
        self.assertIsNone(without_volume["volume_score"])
        self.assertIsNone(without_volume["volume_ratio"])
        self.assertNotEqual(with_volume["score"], without_volume["score"])
        self.assertEqual(without_volume["volume_evidence_status"], "excluded_unverified_or_unavailable")

    def test_missing_volume_reduces_coverage_without_zero_score_penalty(self):
        frame = history(140).drop(columns=["volume"])
        result = score_horizon(frame, HORIZONS[1])
        self.assertEqual(result["coverage_pct"], 90.0)
        self.assertIsNone(result["volume_score"])


    def test_missing_horizon_plan_never_falls_back_to_shared_daily_plan(self):
        frame = history(140)
        candidates = pd.DataFrame([{
            "symbol": "NO_HORIZON", "ins_code": "9", "score": 80,
            "composite_score": 80, "signal_quality_score": 75,
            "close": float(frame["close"].iloc[-1]),
            "volume_audit_status": "verified",
            "trade_plan": {
                "entry_reference": float(frame["close"].iloc[-1]),
                "stop_loss_reference": float(frame["close"].iloc[-1] * 0.9),
                "target_1_2R": float(frame["close"].iloc[-1] * 1.2),
            },
            "trade_plan_by_horizon": {},
        }])
        with tempfile.TemporaryDirectory() as folder:
            result = build_trade_horizon_rankings(
                candidates, {"9": frame}, folder, top_n=1
            )
        row = result["rankings"]["short_term_1_2w"]["candidates"][0]
        self.assertEqual(row["trade_plan_status"], "unavailable")
        self.assertEqual(row["trade_plan_basis"], "no_valid_horizon_trade_plan")
        self.assertIsNone(row["trade_plan_json"])



if __name__ == "__main__":
    unittest.main()
