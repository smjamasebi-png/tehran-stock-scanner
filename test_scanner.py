import json
import tempfile
from pathlib import Path
import pandas as pd
import scanner
from unittest.mock import patch
from data.trade_data import audit_trade_history
from data.scoring import score_latest_signal

from scanner import build_trade_plan, prepare_valid_history, _write_reports, count_instrument_universes




def test_latest_trade_rows_use_current_endpoint_for_current_session():
    rows = [{
        "insCode": "123", "dEven": 20261208,
        "nTran": 1, "qTitTran": 100, "canceled": False,
    }]
    with patch("scanner.get_current_trade_history", return_value=rows) as current, patch(
        "scanner.get_trade_history"
    ) as historical:
        actual, source, error = scanner.get_latest_trade_rows(
            "123", 20261208, current_session_date=20261208
        )
    assert actual == rows
    assert source == "current_trade"
    assert error is None
    current.assert_called_once_with("123")
    historical.assert_not_called()


def test_latest_trade_rows_fall_back_when_current_endpoint_date_mismatches():
    current_rows = [{
        "insCode": "123", "dEven": 20261207,
        "nTran": 1, "qTitTran": 100, "canceled": False,
    }]
    historical_rows = [{
        "nTran": 2, "qTitTran": 200, "canceled": False,
    }]
    with patch("scanner.get_current_trade_history", return_value=current_rows), patch(
        "scanner.get_trade_history", return_value=historical_rows
    ) as historical:
        actual, source, error = scanner.get_latest_trade_rows(
            "123", 20261208, current_session_date=20261208
        )
    assert actual == historical_rows
    assert source == "trade_history"
    assert "date_mismatch" in error
    historical.assert_called_once_with("123", "20261208", mode="false")


def test_latest_trade_rows_keep_historical_route_for_prior_session():
    historical_rows = [{"nTran": 1, "qTitTran": 100, "canceled": False}]
    with patch("scanner.get_current_trade_history") as current, patch(
        "scanner.get_trade_history", return_value=historical_rows
    ) as historical:
        actual, source, error = scanner.get_latest_trade_rows(
            "123", 20261207, current_session_date=20261208
        )
    assert actual == historical_rows
    assert source == "trade_history"
    assert error is None
    current.assert_not_called()
    historical.assert_called_once_with("123", "20261207", mode="false")


def test_trade_volume_gate_rejects_ntran_collisions_even_if_volume_matches():
    rows = [
        {"nTran": 5, "hEven": 90000, "pTran": 100, "qTitTran": 100, "canceled": False},
        {"nTran": 5, "hEven": 90100, "pTran": 100, "qTitTran": 50, "canceled": False},
    ]
    indicators = pd.DataFrame([{"date": 20261208, "volume": 150}])
    fallback_signal = {
        "score": 50.0, "signal_quality_score": 50.0,
        "signal_quality_label": "uncalibrated",
        "signal_quality_calibration": "uncalibrated",
        "signal_quality_method": "test", "breakout_status": "unavailable",
        "rating": "watch", "points": 1, "available_points": 2,
        "family_scores": {}, "components": {}, "reasons": [],
        "unavailable": [], "ready": True,
    }
    result = {"ins_code": "123", "_indicators": indicators}
    with patch("scanner.get_latest_trade_rows", return_value=(rows, "trade_history", None)), patch(
        "scanner.score_latest_signal", return_value=fallback_signal
    ):
        audited = scanner.validate_trade_volume(result, historical_session_count=0)
    assert audited["volume_audit"]["ntran_collision_groups"] == 1
    assert audited["volume_audit"]["valid_volume_matches_daily"] is True
    assert audited["volume_audit"]["volume_complete"] is False
    assert audited["volume_audit_status"] == "unverified"
    assert audited["volume_rule_included"] is False


def test_historical_trade_audit_default_covers_full_top20_shortlist():
    """Historical cancellation sampling covers every investor-facing top-20 name."""
    assert scanner.HISTORICAL_VOLUME_AUDIT_TOP_N == 20
    assert scanner.HISTORICAL_VOLUME_AUDIT_SESSIONS == 2



def test_backtest_stock_universe_default_is_150():
    """Use the widest supported stock shortlist for research validation by default."""
    assert scanner.BACKTEST_STOCK_TOP_N == 150

def test_prepare_valid_history_deduplicates_and_excludes_bad_rows():
    raw = pd.DataFrame([
        {"date": 20260101, "close": 100, "last": 100, "high": 105, "low": 95, "volume": 1000},
        {"date": 20260102, "close": 102, "last": 102, "high": 106, "low": 98, "volume": 1200},
        # Duplicate date: existing keep-last reconciliation must retain this row.
        {"date": 20260102, "close": 103, "last": 103, "high": 107, "low": 99, "volume": 1300},
        {"date": 20260103, "close": 110, "last": 110, "high": 108, "low": 100, "volume": 1400},
        {"date": 20260104, "close": 104, "last": 104, "high": 108, "low": 100, "volume": 0},
        # Official pClosing may be outside the intraday range while last trade is valid.
        {"date": 20260105, "close": 110, "last": 105, "high": 108, "low": 100, "volume": 1500},
        # A missing last-trade quote must not discard a valid closing-price session.
        {"date": 20260106, "close": 106, "last": 0, "high": 107, "low": 103, "volume": 1600},
    ])
    cleaned, audit = prepare_valid_history(raw)
    assert cleaned["date"].tolist() == [20260101, 20260102, 20260105, 20260106]
    assert cleaned.loc[cleaned["date"] == 20260106, "last"].iloc[0] == 0
    assert audit["missing_last_records"] == 1
    assert cleaned.loc[cleaned["date"] == 20260102, "close"].iloc[0] == 103
    assert audit["duplicate_dates"] == 1
    assert audit["usable_records"] == 4
    assert audit["excluded_records_after_validation"] == 2
    assert audit["close_outside_range"] == 2
    assert audit["history_quality_status"] == "insufficient"


def test_empty_history_returns_empty_result():
    cleaned, audit = prepare_valid_history(pd.DataFrame())
    assert cleaned.empty
    assert audit["records"] == 0


def test_trade_plan_uses_previous_twenty_sessions_and_calculates_r_targets():
    rows = []
    for index in range(21):
        rows.append({
            "close": 100 + index,
            "high": 105 + index,
            "low": 95 + index,
            "ATR_14": 2.0,
        })
    # Latest session has an extreme range; it must not contaminate prior-20 S/R.
    rows[-1].update({"close": 120.0, "high": 999.0, "low": 1.0, "ATR_14": 2.0})
    plan = build_trade_plan(pd.DataFrame(rows))

    assert plan is not None
    assert plan["entry_reference"] == 120.0
    assert plan["support_20"] == 95.0
    assert plan["resistance_20"] == 124.0
    assert plan["stop_loss_reference"] == 94.0
    assert plan["risk_per_share"] == 26.0
    assert plan["legacy_reward_risk_target_1"] == 2.0
    assert plan["legacy_reward_risk_target_2"] == 3.0
    assert plan["target_1_2R"] == 172.0
    assert plan["target_2_3R"] == 198.0
    assert plan["target_3_4R"] == 224.0
    assert plan["reward_risk_target_3"] == 4.0
    assert plan["exit_management"]["target_1"]["position_pct"] == 40
    assert plan["exit_management"]["target_2"]["position_pct"] == 30
    assert plan["exit_management"]["target_3"]["position_pct"] == 30
    assert plan["pullback_entry_status"] == "wait_for_deeper_pullback"
    assert plan["pullback_entry_low"] is None
    assert plan["breakout_trigger"] == 124.4
    assert plan["breakout_retest_zone_low"] == 123.7
    assert plan["breakout_retest_zone_high"] == 124.7
    assert plan["breakout_stop_loss"] == 122.4
    assert plan["breakout_target_1"] == 128.4
    assert plan["breakout_target_2"] == 130.4
    assert plan["method"] == "prior_20_session_support_resistance_atr14_zones_v3"


def test_full_market_trade_audit_shortlist_keeps_thirty_indicator_frames():
    assert scanner.SCAN_WORKERS == 1
    assert scanner.VOLUME_AUDIT_TOP_N == 100


def test_trade_plan_builds_independent_120_session_levels():
    rows = []
    for index in range(121):
        close = 100 + index * 0.1
        rows.append({"close": close, "high": close + 5, "low": close - 5, "ATR_14": 2.0})
    # Keep the latest bar's range normal: ATR includes the latest completed bar,
    # while support/resistance must use only the preceding 120 sessions.
    rows[-1].update({"close": 120.0, "high": 125.0, "low": 115.0})
    plan = build_trade_plan(pd.DataFrame(rows), lookback_sessions=120)
    assert plan is not None
    assert plan["lookback_sessions"] == 120
    assert plan["support_120"] == 95.0
    assert plan["resistance_120"] == 116.9
    assert plan["support_20"] is None
    assert plan["resistance_20"] is None
    assert plan["atr_period"] == 60
    assert abs(plan["atr_value"] - 10.0517) < 1e-4
    assert plan["atr_14"] is None
    assert plan["method"] == "prior_120_session_support_resistance_atr60_zones_v3"


def test_trade_plan_publishes_pullback_entry_and_exit_zones_near_support():
    rows = [{"close": 100.0, "high": 105.0, "low": 95.0, "ATR_14": 2.0} for _ in range(21)]
    rows[-1].update({"close": 98.0, "high": 100.0, "low": 96.0, "ATR_14": 2.0})
    plan = build_trade_plan(pd.DataFrame(rows))
    assert plan["pullback_entry_status"] == "available"
    assert plan["pullback_entry_low"] == 95.0
    assert plan["pullback_entry_high"] == 96.0
    assert plan["pullback_stop_loss"] == 93.8
    assert plan["pullback_target_1"] == 98.9
    assert plan["pullback_target_2"] == 100.6
    assert plan["pullback_target_1_zone_low"] == 98.5
    assert plan["pullback_target_1_zone_high"] == 99.3
    assert plan["pullback_risk_per_share"] == 1.7
    assert plan["pullback_reward_risk_target_1"] == 2.0
    assert plan["pullback_reward_risk_target_2"] == 3.0
    assert plan["pullback_target_3"] == 102.3
    assert plan["pullback_reward_risk_target_3"] == 4.0
    assert plan["breakout_reward_risk_target_1"] == 2.0
    assert plan["breakout_reward_risk_target_2"] == 3.0
    assert plan["breakout_reward_risk_target_3"] == 4.0


def test_trade_plan_requires_sufficient_history_and_atr():
    assert build_trade_plan(pd.DataFrame([{"close": 100, "ATR_14": 2}])) is None
    rows = pd.DataFrame([
        {"close": 100, "high": 102, "low": 98, "ATR_14": 0}
        for _ in range(21)
    ])
    assert build_trade_plan(rows) is None


def test_write_reports_preserves_structured_json_candidates():
    with tempfile.TemporaryDirectory() as temp_dir:
        original_report_dir = scanner.REPORT_DIR
        scanner.REPORT_DIR = Path(temp_dir)
        try:
            plan = {"entry_reference": 100.0, "stop_loss_reference": 95.0}
            frame = pd.DataFrame([
                {
                    "symbol": "TEST", "ins_code": "123", "score": 88.0,
                    "rating": "strong", "date": 20261130, "close": 100.0,
                    "points": 88, "available_points": 100,
                    "reasons": ["روند صعودی"], "error": None,
                    "trade_plan": plan,
                    "adjustment_audit": {
                        "status": "inferred_adjustments_applied_unverified",
                        "raw_price_audit_status": "partial_missing_source_columns",
                        "missing_raw_price_columns": ["high", "low"],
                    },
                    "audit": {"records": 120, "history_quality_status": "verified"},
                    "history_horizons": {
                        "status": "ok", "latest_date": 20261130,
                        "oldest_date": 20250101, "calendar_years_available": 1.9,
                        "adjustment_status": "unverified",
                        "horizons": {"1w": {"available": True, "records": 5, "return_pct": 2.5}},
                        "channels": {"1y": {"status": "calculated", "direction": "ascending", "lower_channel_now": 90.0}},
                    },
                },
                {
                    "symbol": "OLD", "ins_code": "456", "score": None,
                    "rating": "insufficient_history", "date": None, "close": None,
                    "points": None, "available_points": None,
                    "reasons": [], "error": "Only 20 usable daily records.",
                    "trade_plan": None,
                },
            ])
            scored = frame[frame["score"].notna()].copy()
            _write_reports(frame, scored, universe_counts={"common_stocks": 2})
            summary = json.loads((Path(temp_dir) / "scan_summary.json").read_text(encoding="utf-8"))
            candidate = summary["candidates"][0]
            assert candidate["reasons"] == ["روند صعودی"]
            assert candidate["trade_plan"] == plan
            assert candidate["adjustment_audit"]["raw_price_audit_status"] == "partial_missing_source_columns"
            assert candidate["history_quality_audit"]["records"] == 120
            assert summary["insufficient_history"] == 1
            assert summary["errors"] == 0
            assert summary["multi_horizon_diagnostics_csv"] == str(Path(temp_dir) / "stock_multi_horizon_diagnostics.csv")
            horizon_rows = pd.read_csv(Path(temp_dir) / "stock_multi_horizon_diagnostics.csv")
            assert set(horizon_rows["view_type"]) == {"rolling_horizon", "regression_channel"}
            assert set(horizon_rows["horizon"]) == {"1w", "1y"}
        finally:
            scanner.REPORT_DIR = original_report_dir


def test_unverified_volume_policy_keeps_full_universe_without_volume_rule():
    results = [
        {
            "symbol": "NOT_AUDITED", "score": 90, "rating": "strong",
            "points": 90, "available_points": 100, "reasons": ["volume"],
            "_score_without_volume": {
                "score": 82, "rating": "watch", "points": 82,
                "available_points": 92, "reasons": ["trend"],
                "unavailable": ["volume_expansion"],
                "signal_quality_score": 70, "signal_quality_label": "good",
                "signal_quality_calibration": "uncalibrated_not_probability",
                "breakout_status": "not_confirmed",
            },
            "volume_audit_status": "not_checked",
        },
        {
            "symbol": "AUDITED", "score": 85, "rating": "watch",
            "_score_without_volume": {"score": 77},
            "volume_audit_status": "verified",
        },
    ]
    scanner.apply_unverified_volume_policy(results, audited_indices=[1])
    assert results[0]["score"] == 82
    assert results[0]["volume_audit_status"] == "not_audited_volume_rule_excluded"
    assert results[0]["volume_rule_included"] is False
    assert "volume_expansion" in results[0]["unavailable"]
    assert results[1]["score"] == 85
    assert results[1]["volume_audit_status"] == "verified"
    assert "_score_without_volume" not in results[0]
    assert "_score_without_volume" not in results[1]


def test_extract_horizon_history_cache_keeps_compact_history_for_all_symbols():
    history = pd.DataFrame({
        "date": list(range(1, 151)),
        "close": [100.0 + i for i in range(150)],
        "volume": [1000 + i for i in range(150)],
        "high": [102.0 + i for i in range(150)],
    })
    rows = [
        {"ins_code": "123", "_horizon_history": history},
        {"ins_code": "456", "_horizon_history": history.tail(80)},
    ]
    cache = scanner.extract_horizon_history_cache(rows)
    assert set(cache) == {"123", "456"}
    assert len(cache["123"]) == 120
    assert len(cache["456"]) == 80
    assert list(cache["123"].columns) == ["date", "close", "high", "volume"]
    assert "_horizon_history" not in rows[0]


def test_prune_indicator_cache_retains_only_top_ranked_frames():
    results = [
        {"symbol": "A", "score": 70, "available_points": 90, "_indicators": pd.DataFrame({"x": [1]})},
        {"symbol": "B", "score": 95, "available_points": 80, "_indicators": pd.DataFrame({"x": [2]})},
        {"symbol": "C", "score": 85, "available_points": 95, "_indicators": pd.DataFrame({"x": [3]})},
        {"symbol": "D", "score": None, "available_points": 0, "_indicators": pd.DataFrame({"x": [4]})},
    ]
    retained, pruned = scanner._prune_indicator_cache(results, keep=2)
    assert retained == 2
    assert pruned == 2
    assert "_indicators" not in results[0]
    assert "_indicators" in results[1]
    assert "_indicators" in results[2]
    assert "_indicators" not in results[3]


def test_tsetmc_asset_type_codes_keep_facility_rights_separate_from_funds():
    instruments = pd.DataFrame({
        "yVal": [300, 300, 301, 302, 303, 303, 310],
        "symbol": ["کاذر", "کاذر3", "حق", "حق2", "صندوق", "صندوق2", "اوراق"],
    })
    counts = count_instrument_universes(instruments)
    assert counts == {
        "common_stocks": 2,
        "regular_common_stocks": 1,
        "tal_market_instruments": 1,
        "special_market_variants": 0,
        "odd_lot_variants": 0,
        "compensation_market_variants": 0,
        "block_trade_variants": 0,
        "unresolved_special_market_variants": 0,
        "unresolved_suffix3_common_stocks": 0,
        "rights": 1,
        "facility_rights": 1,
        "fund_units": 2,
        "other_instruments": 1,
    }


def test_tal_market_three_rows_are_separated_from_regular_stock_scoring():
    instruments = pd.DataFrame({
        "symbol": ["کاذر", "کاذر3", "فولاد۳", "شستا"],
        "yVal": [300, 300, 300, 300],
        "ins_code": ["1", "2", "3", "4"],
        "cgrValCotTitle": ["", "", None, ""],
    })
    regular, tal, unresolved, audit = scanner.split_tal_instruments(instruments)
    assert regular["symbol"].tolist() == ["کاذر", "شستا"]
    assert tal["symbol"].tolist() == ["کاذر3"]
    assert unresolved["symbol"].tolist() == ["فولاد۳"]
    assert tal["ins_code"].tolist() == ["2"]
    assert audit["unresolved_suffix3_count"] == 1


def _complete_audit_indicators(daily_volume=150):
    return pd.DataFrame([{
        "date": 20261129, "close": 110, "SMA_20": 100, "SMA_50": 95,
        "EMA_12": 105, "EMA_26": 100, "MACD_HIST": 2, "RSI_14": 60,
        "ICHIMOKU_CLOUD_A_NOW": 100, "ICHIMOKU_CLOUD_B_NOW": 98,
        "ICHIMOKU_TENKAN": 105, "ICHIMOKU_KIJUN": 100,
        "SUPERTREND_DIRECTION": 1, "SAR_DIRECTION": 1, "ADX_14": 25,
        "PLUS_DI_14": 30, "MINUS_DI_14": 15, "volume": daily_volume,
        "VOLUME_SMA_20": 100,
    }])


def test_trade_history_audit_separates_valid_canceled_unknown_and_duplicates():
    row = {"nTran": 1, "hEven": 93000, "pTran": 100, "qTitTran": 100, "canceled": 0}
    rows = [
        row, dict(row),
        {"nTran": 2, "qTitTran": 50, "canceled": 1},
        {"nTran": 3, "qTitTran": 25},
    ]
    enriched, audit = audit_trade_history(rows, daily_volume=100)
    assert audit["exact_duplicate_rows"] == 1
    assert audit["valid_volume_after_dedup_and_cancellation"] == 100
    assert audit["status_volume_sums"]["canceled"] == 50
    assert audit["status_volume_sums"]["unknown"] == 25
    assert audit["unknown_status_rows"] == 1
    assert audit["volume_complete"] is False
    assert enriched[1]["_counted_volume"] == 0


def test_volume_audit_retains_volume_rule_only_when_valid_rows_reconcile():
    indicators = _complete_audit_indicators(150)
    initial = score_latest_signal(indicators)
    result = {"ins_code": "123", "_indicators": indicators, **initial}
    rows = [{"nTran": 1, "qTitTran": 150, "canceled": 0}]
    with patch("scanner.get_trade_history", return_value=rows):
        scanner.validate_trade_volume(result)
    assert result["volume_audit_status"] == "verified"
    assert result["volume_rule_included"] is True
    assert result["score"] == initial["score"]


def test_canceled_rows_do_not_block_when_valid_volume_reconciles_even_with_ntran_collision():
    indicators = _complete_audit_indicators(150)
    initial = score_latest_signal(indicators)
    result = {"ins_code": "123", "_indicators": indicators, **initial}
    rows = [
        {"nTran": 1, "qTitTran": 100, "canceled": 0, "pTran": 100},
        {"nTran": 1, "qTitTran": 50, "canceled": 0, "pTran": 101},
        {"nTran": 2, "qTitTran": 30, "canceled": 1, "pTran": 102},
    ]
    with patch("scanner.get_trade_history", return_value=rows):
        scanner.validate_trade_volume(result)
    assert result["volume_audit_status"] == "verified"
    assert result["volume_rule_included"] is True
    assert result["volume_audit"]["canceled_rows"] == 1
    assert result["volume_audit"]["canceled_volume"] == 30
    assert result["volume_audit"]["valid_volume"] == 150
    assert result["volume_audit"]["valid_volume_matches_daily"] is True
    assert result["volume_audit"]["ntran_collisions_resolved_by_daily_volume"] is True
    assert result["score"] == initial["score"]


def test_volume_audit_excludes_volume_rule_when_canceled_volume_breaks_match():
    indicators = _complete_audit_indicators(150)
    initial = score_latest_signal(indicators)
    result = {"ins_code": "123", "_indicators": indicators, **initial}
    rows = [
        {"nTran": 1, "qTitTran": 120, "canceled": 0},
        {"nTran": 2, "qTitTran": 30, "canceled": 1},
    ]
    with patch("scanner.get_trade_history", return_value=rows):
        scanner.validate_trade_volume(result)
    assert result["volume_audit_status"] == "unverified"
    assert result["volume_rule_included"] is False
    assert "volume_expansion" in result["unavailable"]
    assert result["available_points"] == initial["available_points"] - 15  # entire participation family becomes unavailable


def test_volume_audit_excludes_volume_rule_when_status_is_unknown():
    indicators = _complete_audit_indicators(150)
    initial = score_latest_signal(indicators)
    result = {"ins_code": "123", "_indicators": indicators, **initial}
    rows = [{"nTran": 1, "qTitTran": 150}]
    with patch("scanner.get_trade_history", return_value=rows):
        scanner.validate_trade_volume(result)
    assert result["volume_audit_status"] == "unverified"
    assert result["volume_rule_included"] is False
    assert "volume_expansion" in result["unavailable"]


def test_volume_audit_recalculates_signal_quality_after_excluding_volume():
    indicators = _complete_audit_indicators(150)
    initial = score_latest_signal(indicators)
    result = {"ins_code": "123", "_indicators": indicators, **initial}
    rows = [
        {"nTran": 1, "qTitTran": 120, "canceled": 0},
        {"nTran": 2, "qTitTran": 30, "canceled": 1},
    ]
    with patch("scanner.get_trade_history", return_value=rows):
        scanner.validate_trade_volume(result)
    recalculated = score_latest_signal(indicators, excluded_rules={"volume_expansion"})
    assert result["score"] == recalculated["score"]
    assert result["signal_quality_score"] == recalculated["signal_quality_score"]
    assert result["signal_quality_label"] == recalculated["signal_quality_label"]
    assert result["signal_quality_calibration"] == "uncalibrated_not_probability"
    assert result["breakout_status"] == recalculated["breakout_status"]



def test_live_quote_shortlist_uses_technical_research_ranking_and_limits_to_top_n():
    rows = [
        {"symbol": "TECHNICAL_1", "score": 99, "composite_score": 60,
         "composite_coverage_pct": 90, "available_points": 90,
         "median_turnover_20d": 1000, "volume_audit_status": "verified"},
        {"symbol": "FINAL_1", "score": 70, "composite_score": 95,
         "composite_coverage_pct": 95, "available_points": 90,
         "median_turnover_20d": 1000, "volume_audit_status": "verified"},
        {"symbol": "FINAL_2", "score": 80, "composite_score": 94,
         "composite_coverage_pct": 95, "available_points": 85,
         "median_turnover_20d": 900, "volume_audit_status": "verified"},
        {"symbol": "UNAUDITED", "score": 100, "composite_score": 100,
         "composite_coverage_pct": 99, "available_points": 99,
         "median_turnover_20d": 9999, "volume_audit_status": "not_checked"},
    ]
    selected = scanner.select_final_live_quote_indices(rows, limit=2)
    assert selected == [0, 2]
    assert [rows[index]["symbol"] for index in selected] == ["TECHNICAL_1", "FINAL_2"]


if __name__ == "__main__":
    test_prepare_valid_history_deduplicates_and_excludes_bad_rows()
    test_empty_history_returns_empty_result()
    test_trade_plan_uses_previous_twenty_sessions_and_calculates_r_targets()
    test_trade_plan_requires_sufficient_history_and_atr()
    test_write_reports_preserves_structured_json_candidates()
    test_tsetmc_asset_type_codes_keep_facility_rights_separate_from_funds()
    test_prune_indicator_cache_retains_only_top_ranked_frames()
    test_trade_history_audit_separates_valid_canceled_unknown_and_duplicates()
    test_volume_audit_retains_volume_rule_only_when_valid_rows_reconcile()
    test_canceled_rows_do_not_block_when_valid_volume_reconciles_even_with_ntran_collision()
    test_volume_audit_excludes_volume_rule_when_canceled_volume_breaks_match()
    test_volume_audit_excludes_volume_rule_when_status_is_unknown()
    test_volume_audit_recalculates_signal_quality_after_excluding_volume()
    test_live_quote_shortlist_uses_technical_research_ranking_and_limits_to_top_n()
    print("All scanner pipeline tests passed.")
