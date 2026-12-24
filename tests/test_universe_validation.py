import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import run_universe_validation as validation


class UniverseValidationTests(unittest.TestCase):
    def make_history(self, rows=150):
        dates = [20250000 + index + 1 for index in range(rows)]
        close = [1000.0 + index for index in range(rows)]
        return pd.DataFrame({
            "date": dates,
            "open": close,
            "high": [value + 10 for value in close],
            "low": [value - 10 for value in close],
            "close": close,
            "volume": [10000.0] * rows,
        })

    def test_prepare_history_excludes_invalid_ohlcv_and_sorts_dates(self):
        frame = self.make_history(125)
        frame.loc[0, "volume"] = 0
        frame.loc[1, "open"] = frame.loc[1, "high"] + 1
        cleaned, audit = validation.prepare_validation_history(frame)
        self.assertEqual(len(cleaned), 123)
        self.assertEqual(cleaned["date"].tolist(), sorted(cleaned["date"].tolist()))
        self.assertEqual(audit["input_rows"], 125)
        self.assertEqual(audit["usable_rows"], 123)

    def test_prepare_history_excludes_close_outside_ohlc_range(self):
        frame = self.make_history(125)
        frame.loc[2, "close"] = frame.loc[2, "high"] + 1
        frame.loc[3, "close"] = frame.loc[3, "low"] - 1
        cleaned, audit = validation.prepare_validation_history(frame)
        self.assertEqual(len(cleaned), 123)
        self.assertEqual(audit["close_outside_high_low_rows"], 2)
        self.assertTrue(
            cleaned["close"].between(cleaned["low"], cleaned["high"]).all()
        )

    def test_score_uses_only_causal_indicator_row_at_each_signal_date(self):
        history = self.make_history(150)
        indicator_frame = pd.DataFrame({"dummy": range(len(history))})
        observed_lengths = []

        def fake_score(frame):
            observed_lengths.append(len(frame))
            return {
                "ready": True,
                "score": float(frame["dummy"].iloc[-1]),
                "available_points": 80,
                "family_scores": {
                    "trend": {"score": 70.0},
                    "momentum": {"score": 60.0},
                    "participation": {"score": 50.0},
                    "trend_strength": {"score": 80.0},
                },
                "components": {"trend": 0.77, "momentum": 0.63},
            }

        with patch.object(validation, "calculate_indicators", return_value=indicator_frame), \
             patch.object(validation, "add_volume_average", side_effect=lambda frame: frame), \
             patch.object(validation, "score_latest_signal", side_effect=fake_score):
            rows, audit = validation.score_symbol_history(
                history, "نماد", "123", min_history=120, horizons=(5, 10, 20)
            )

        self.assertTrue(rows)
        self.assertEqual(set(observed_lengths), {1})
        self.assertEqual(len(rows), len(observed_lengths) * 3)
        self.assertEqual(audit["status"], "completed")
        self.assertEqual({row["technical_score"] for row in rows}, set(range(119, 130)))
        self.assertTrue(all(row["family_trend_score"] == 70.0 for row in rows))
        self.assertTrue(all(row["family_momentum_score"] == 60.0 for row in rows))
        self.assertTrue(all(row["feature_trend"] == 0.77 for row in rows))
        self.assertTrue(all(row["feature_momentum"] == 0.63 for row in rows))

    def test_asof_predictor_score_is_invariant_to_future_corporate_events(self):
        dates = pd.bdate_range("2025-01-01", periods=155)
        close = [200.0] * 130 + [100.0] * 25
        history = pd.DataFrame({
            "date": dates.strftime("%Y%m%d").astype(int),
            "open": close,
            "high": [value * 1.02 for value in close],
            "low": [value * 0.98 for value in close],
            "close": close,
            "volume": [10000.0] * len(close),
        })
        event_date = int(history.iloc[130]["date"])
        events = {
            "price_adjustments": [{
                "dEven": event_date,
                "pClosing": 100.0,
                "pClosingNotAdjusted": 200.0,
            }],
            "share_changes": [],
        }

        def fake_indicators(frame):
            return pd.DataFrame({"dummy": frame["close"].tolist()})

        def fake_score(frame):
            return {
                "ready": True,
                "score": float(frame["dummy"].iloc[-1]),
                "available_points": 100,
                "family_scores": {},
            }

        with patch.object(validation, "calculate_indicators", side_effect=fake_indicators), \
             patch.object(validation, "add_volume_average", side_effect=lambda frame: frame), \
             patch.object(validation, "score_latest_signal", side_effect=fake_score):
            without_future_event, _ = validation.score_symbol_history(
                history, "نماد", "123", min_history=120, horizons=(5,), corporate_events={}
            )
            with_future_event, audit = validation.score_symbol_history(
                history, "نماد", "123", min_history=120, horizons=(5,), corporate_events=events
            )

        before_date = int(history.iloc[125]["date"])
        before_a = {row["signal_date"]: row["technical_score"] for row in without_future_event
                    if row["signal_date"] <= before_date}
        before_b = {row["signal_date"]: row["technical_score"] for row in with_future_event
                    if row["signal_date"] <= before_date}
        self.assertEqual(before_a, before_b)
        self.assertEqual(audit["predictor_temporal_scope"],
                         "events_and_observations_known_through_each_signal_date")
        self.assertEqual(audit["outcome_adjustment_status"],
                         "tsetmc_events_applied_source_unverified")
        self.assertGreater(audit["indicator_calculation_passes"], 1)
        self.assertTrue(all(row["predictor_as_of_date"] == row["signal_date"]
                            for row in with_future_event))

    def test_reference_break_after_signal_does_not_change_earlier_predictor(self):
        dates = pd.bdate_range("2025-01-01", periods=155)
        close = [200.0] * 130 + [100.0] * 25
        history = pd.DataFrame({
            "date": dates.strftime("%Y%m%d").astype(int),
            "open": close,
            "high": [value * 1.02 for value in close],
            "low": [value * 0.98 for value in close],
            "close": close,
            "price_yesterday": [200.0] * 130 + [100.0] * 25,
            "volume": [10000.0] * len(close),
        })

        def fake_indicators(frame):
            return pd.DataFrame({"dummy": frame["close"].tolist()})

        def fake_score(frame):
            return {
                "ready": True, "score": float(frame["dummy"].iloc[-1]),
                "available_points": 100, "family_scores": {},
            }

        with patch.object(validation, "calculate_indicators", side_effect=fake_indicators), \
             patch.object(validation, "add_volume_average", side_effect=lambda frame: frame), \
             patch.object(validation, "score_latest_signal", side_effect=fake_score):
            rows, audit = validation.score_symbol_history(
                history, "نماد", "123", min_history=120, horizons=(5,), corporate_events={}
            )
        before_date = int(history.iloc[125]["date"])
        self.assertTrue(all(row["technical_score"] == 200.0 for row in rows
                            if row["signal_date"] <= before_date))
        self.assertGreater(audit["predictor_event_regime_count"], 1)

    def test_event_regime_limit_fails_closed_instead_of_slow_unsafe_fallback(self):
        history = self.make_history(150)
        events = {
            "price_adjustments": [
                {"dEven": int(history.iloc[index]["date"]),
                 "pClosing": 100.0, "pClosingNotAdjusted": 200.0}
                for index in range(1, 45)
            ],
            "share_changes": [],
        }
        rows, audit = validation.score_symbol_history(
            history, "نماد", "123", min_history=120, horizons=(5,),
            corporate_events=events, max_event_regimes=10,
        )
        self.assertEqual(rows, [])
        self.assertEqual(audit["status"], "too_many_event_regimes")
        self.assertTrue(audit["event_regime_limit_exceeded"])

    def test_unready_scores_do_not_create_forward_observations(self):
        history = self.make_history(150)
        indicator_frame = pd.DataFrame({"dummy": range(len(history))})
        with patch.object(validation, "calculate_indicators", return_value=indicator_frame), \
             patch.object(validation, "add_volume_average", side_effect=lambda frame: frame), \
             patch.object(validation, "score_latest_signal", return_value={"ready": False, "score": None}):
            rows, audit = validation.score_symbol_history(
                history, "نماد", "123", min_history=120, horizons=(5, 10, 20)
            )
        self.assertEqual(rows, [])
        self.assertGreater(audit["skipped_or_unready_scores"], 0)

    def test_market_filter_audit_reports_codes_missing_from_market_zero(self):
        payloads = {
            0: [
                {"insCode": "100", "yVal": 300, "flow": 1},
                {"insCode": "200", "yVal": 300, "flow": 1},
            ],
            1: [{"insCode": "100", "yVal": 300, "flow": 1}],
            2: [
                {"insCode": "200", "yVal": 300, "flow": 2},
                {"insCode": "300", "yVal": 300, "flow": 2},
            ],
            4: [{"insCode": "900", "yVal": 303, "flow": 4}],
        }
        result = validation.summarize_market_filter_payloads(payloads)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["market_zero_unique_common_stock_codes"], 2)
        self.assertEqual(result["union_unique_common_stock_codes"], 3)
        self.assertEqual(result["union_additional_vs_market_zero"], 1)
        self.assertEqual(result["market_filter_comparison_semantics"], "distinct_code_sets_observed")
        self.assertEqual(
            result["market_specific_codes_missing_from_market_zero"]["2"]["sample"],
            ["300"],
        )

    def test_identical_market_filter_results_are_marked_inconclusive(self):
        rows = [
            {"insCode": "100", "yVal": 300, "flow": 1},
            {"insCode": "200", "yVal": 300, "flow": 1},
        ]
        result = validation.summarize_market_filter_payloads({
            market: rows for market in (0, 1, 2, 4)
        })
        self.assertEqual(result["status"], "complete")
        self.assertTrue(result["all_requested_filters_available"])
        self.assertTrue(result["all_requested_filters_identical_common_stock_sets"])
        self.assertEqual(
            result["market_filter_comparison_semantics"],
            "inconclusive_identical_code_sets",
        )
        self.assertIn("cannot establish", result["interpretation"])
        self.assertTrue(result["all_requested_full_payloads_identical"])
        self.assertEqual(
            result["filters"]["0"]["instrument_type_distribution"],
            {"300": 2},
        )

    def test_identical_common_stock_sets_still_report_other_type_payload_differences(self):
        base = [{"insCode": "100", "yVal": 300, "flow": 1}]
        payloads = {
            0: base,
            1: base,
            2: base + [{"insCode": "301", "yVal": 301, "flow": 2}],
            4: base,
        }
        result = validation.summarize_market_filter_payloads(payloads)
        self.assertTrue(result["all_requested_filters_identical_common_stock_sets"])
        self.assertFalse(result["all_requested_full_payloads_identical"])
        self.assertEqual(
            result["filters"]["2"]["instrument_type_distribution"],
            {"300": 1, "301": 1},
        )
        self.assertIn("full payloads differ", result["interpretation"])

    def test_source_metadata_is_preserved_per_market_filter(self):
        result = validation.summarize_market_filter_payloads(
            {0: [{"insCode": "100", "yVal": 300}]},
            source_metadata={0: {"source": "cdn.tsetmc.com", "http_status": 200}},
        )
        self.assertEqual(
            result["source_metadata"]["0"]["source"],
            "cdn.tsetmc.com",
        )

    def test_market_filter_audit_preserves_long_instrument_codes_exactly(self):
        long_code = 12345678901234567
        result = validation.summarize_market_filter_payloads({
            0: [{"insCode": long_code, "yVal": 300, "flow": 1}],
            1: [{"insCode": long_code, "yVal": 300, "flow": 1}],
            2: [],
            4: [],
        })
        self.assertEqual(
            result["market_zero_common_stock_codes"],
            ["12345678901234567"],
        )

    def test_governance_requires_all_horizons_and_never_approves_survivor_only_data(self):
        summary = [
            {
                "partition": "test",
                "horizon_sessions": horizon,
                "observations": 1500,
                "symbols": 150,
                "cross_sectional_dates": 90,
                "cross_sectional_technical_spearman_mean": 0.04,
                "cross_sectional_technical_positive_day_fraction": 0.61,
                "cross_sectional_top_bottom_return_spread_pct": 0.75,
            }
            for horizon in validation.DEFAULT_HORIZONS
        ]
        result = validation.evaluate_technical_score_governance({
            "summary": summary,
            "audit": {"embargo_verified": True},
        })
        self.assertEqual(result["directional_validation_status"], "passed")
        self.assertFalse(result["entry_review_eligible"])
        self.assertEqual(result["entry_review_block_reason"], "point_in_time_universe_required")

    def test_governance_fails_closed_when_any_horizon_has_negative_rank_edge(self):
        summary = [
            {
                "partition": "test",
                "horizon_sessions": horizon,
                "observations": 1500,
                "symbols": 150,
                "cross_sectional_dates": 90,
                "cross_sectional_technical_spearman_mean": -0.02 if horizon == 20 else 0.04,
                "cross_sectional_technical_positive_day_fraction": 0.61,
                "cross_sectional_top_bottom_return_spread_pct": -0.1 if horizon == 20 else 0.75,
            }
            for horizon in validation.DEFAULT_HORIZONS
        ]
        result = validation.evaluate_technical_score_governance({
            "summary": summary,
            "audit": {"embargo_verified": True},
        })
        self.assertEqual(result["directional_validation_status"], "failed_closed")
        self.assertFalse(result["entry_review_eligible"])
        self.assertTrue(any(reason.startswith("h20:") for reason in result["failure_reasons"]))

    def test_missing_full_universe_file_never_falls_back_to_shortlist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pd.DataFrame([{"symbol": "نماد", "ins_code": "123"}]).to_csv(
                root / "top_candidates.csv", index=False
            )
            with patch.object(validation, "REPORT_DIR", root):
                with self.assertRaises(FileNotFoundError):
                    validation.run_universe_validation(max_symbols=1)


    def test_default_full_universe_winner_research_covers_short_and_medium_horizons(self):
        self.assertEqual(validation.DEFAULT_HORIZONS, (5, 10, 20, 60, 120))

    def test_governance_fails_closed_when_long_horizon_is_missing(self):
        summary = [
            {
                "partition": "test",
                "horizon_sessions": horizon,
                "observations": 1500,
                "symbols": 150,
                "cross_sectional_dates": 90,
                "cross_sectional_technical_spearman_mean": 0.04,
                "cross_sectional_technical_positive_day_fraction": 0.61,
                "cross_sectional_top_bottom_return_spread_pct": 0.75,
            }
            for horizon in (5, 10, 20, 60)
        ]
        result = validation.evaluate_technical_score_governance({
            "summary": summary,
            "audit": {"embargo_verified": True},
        })
        self.assertEqual(result["directional_validation_status"], "failed_closed")
        self.assertFalse(result["entry_review_eligible"])
        self.assertIn(120, result["required_horizons_sessions"])
        self.assertIn("h120:missing_test_horizon", result["failure_reasons"])


if __name__ == "__main__":
    unittest.main()
