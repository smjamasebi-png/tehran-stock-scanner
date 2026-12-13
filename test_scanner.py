import json
import tempfile
from pathlib import Path
import pandas as pd
import scanner
from unittest.mock import patch
from data.trade_data import audit_trade_history
from data.scoring import score_latest_signal

from scanner import build_trade_plan, prepare_valid_history, _write_reports, count_instrument_universes, split_tal_instruments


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
    ])
    cleaned, audit = prepare_valid_history(raw)
    assert cleaned["date"].tolist() == [20260101, 20260102, 20260105]
    assert cleaned.loc[cleaned["date"] == 20260102, "close"].iloc[0] == 103
    assert audit["duplicate_dates"] == 1
    assert audit["usable_records"] == 3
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
    assert plan["method"] == "prior_20_session_support_resistance_atr14_zones_v2"


def test_trade_plan_supports_independent_120_session_medium_horizon():
    rows = []
    for index in range(121):
        rows.append({
            "close": 100 + index * 0.1,
            "high": 105 + index * 0.1,
            "low": 95 + index * 0.1,
            "ATR_14": 2.0,
        })
    rows[-1].update({"close": 120.0, "high": 999.0, "low": 1.0, "ATR_14": 2.0})
    plan = build_trade_plan(pd.DataFrame(rows), lookback_sessions=120)
    assert plan is not None
    assert plan["lookback_sessions"] == 120
    assert plan["support_120"] == 95.0
    assert plan["resistance_120"] == 116.9
    assert plan["support_20"] is None
    assert plan["resistance_20"] is None


def test_trade_plan_publishes_pullback_entry_and_exit_zones_near_support():
    rows = [{"close": 100.0, "high": 105.0, "low": 95.0, "ATR_14": 2.0} for _ in range(21)]
    rows[-1].update({"close": 98.0, "high": 100.0, "low": 96.0, "ATR_14": 2.0})
    plan = build_trade_plan(pd.DataFrame(rows))
    assert plan["pullback_entry_status"] == "available"
    assert plan["pullback_entry_low"] == 95.0
    assert plan["pullback_entry_high"] == 96.0
    assert plan["pullback_stop_loss"] == 92.6
    assert plan["pullback_target_1"] == 101.3
    assert plan["pullback_target_2"] == 104.2
    assert plan["pullback_target_1_zone_low"] == 100.9
    assert plan["pullback_target_1_zone_high"] == 101.7
    assert plan["pullback_risk_per_share"] == 2.9
    assert plan["pullback_reward_risk_target_1"] == 2.0
    assert plan["pullback_reward_risk_target_2"] == 3.0
    assert plan["pullback_target_3"] == 107.1
    assert plan["pullback_reward_risk_target_3"] == 4.0
    assert plan["breakout_reward_risk_target_1"] == 2.0
    assert plan["breakout_reward_risk_target_2"] == 3.0
    assert plan["breakout_reward_risk_target_3"] == 4.0


def test_live_quote_is_separate_from_daily_trade_plan_and_uses_last_trade():
    result = {
        "ins_code": "123",
        "trade_plan": {
            "pullback_entry_status": "available",
            "pullback_entry_low": 95.0,
            "pullback_entry_high": 97.0,
            "breakout_trigger": 110.0,
        },
    }
    quote = {
        "ins_code": "123", "last": 96.0, "close": 95.5,
        "open_price": 94.0, "previous_close": 93.0,
        "volume": 120000, "trades": 55,
        "marketwatch_price_status": "valid", "hEven": "132900",
    }
    scanner.attach_live_market_quote(result, quote, "2026-12-01T10:00:00+00:00")
    assert result["live_quote"]["last_trade_price"] == 96.0
    assert result["live_quote"]["official_closing_price"] == 95.5
    assert result["live_quote"]["opening_price"] == 94.0
    assert result["live_execution_status"] == "inside_pullback_entry_zone_review_order_book"
    assert result["trade_plan"]["pullback_entry_low"] == 95.0


def test_live_quote_never_marks_no_trade_symbol_as_executable():
    result = {"ins_code": "123", "trade_plan": {"pullback_entry_status": "available"}}
    quote = {
        "ins_code": "123", "last": 96.0, "close": 95.5,
        "open_price": 94.0, "previous_close": 93.0,
        "volume": 0, "trades": 0,
        "marketwatch_price_status": "valid",
    }
    scanner.attach_live_market_quote(result, quote, "2026-12-01T10:00:00+00:00")
    assert result["live_quote"]["status"] == "no_trade_today"
    assert result["live_execution_status"] == "not_executable_no_confirmed_trade_today"


def test_live_quote_missing_data_is_fail_closed():
    result = {"ins_code": "123"}
    scanner.attach_live_market_quote(result, None, "2026-12-01T10:00:00+00:00")
    assert result["live_quote"]["status"] == "unavailable"
    assert result["live_execution_status"] == "unavailable_no_live_quote"


def test_live_quote_official_close_only_is_explicit_and_never_executable():
    result = {"ins_code": "123", "trade_plan": {"breakout_trigger": 110.0}}
    quote = {
        "ins_code": "123", "last": 0, "close": 95.5,
        "open_price": 94.0, "previous_close": 93.0,
        "volume": 120000, "trades": 55,
        "marketwatch_price_status": "incomplete_use_daily_history",
        "hEven": "132900",
    }
    scanner.attach_live_market_quote(result, quote, "2026-12-01T10:00:00+00:00")
    assert result["live_quote"]["status"] == "official_close_only"
    assert result["live_quote"]["last_trade_price"] is None
    assert result["live_quote"]["official_closing_price"] == 95.5
    assert result["live_execution_status"] == "not_executable_official_close_only"


def test_live_quote_stale_trade_time_blocks_entry():
    result = {"ins_code": "123", "trade_plan": {
        "pullback_entry_status": "available",
        "pullback_entry_low": 95.0,
        "pullback_entry_high": 97.0,
        "breakout_trigger": 110.0,
    }}
    quote = {
        "ins_code": "123", "last": 96.0, "close": 95.5,
        "open_price": 94.0, "previous_close": 93.0,
        "volume": 120000, "trades": 55,
        "marketwatch_price_status": "valid", "hEven": "120000",
    }
    scanner.attach_live_market_quote(result, quote, "2026-12-01T10:00:00+00:00")
    assert result["live_quote"]["freshness"]["status"] == "stale"
    assert result["live_execution_status"] == "stale_live_quote_do_not_enter"


def test_live_quote_unparseable_trade_time_blocks_entry():
    result = {"ins_code": "123", "trade_plan": {
        "pullback_entry_status": "available",
        "pullback_entry_low": 95.0,
        "pullback_entry_high": 97.0,
        "breakout_trigger": 110.0,
    }}
    quote = {
        "ins_code": "123", "last": 96.0, "close": 95.5,
        "open_price": 94.0, "previous_close": 93.0,
        "volume": 120000, "trades": 55,
        "marketwatch_price_status": "valid", "hEven": "unknown",
    }
    scanner.attach_live_market_quote(result, quote, "2026-12-01T10:00:00+00:00")
    assert result["live_quote"]["freshness"]["status"] == "unverified"
    assert result["live_execution_status"] == "quote_freshness_unverified_do_not_enter"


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


def test_tsetmc_asset_type_codes_keep_unclassified_303_separate_from_funds():
    instruments = pd.DataFrame({"yVal": [300, 300, 301, 302, 303, 303, 310]})
    counts = count_instrument_universes(instruments)
    assert counts["common_stocks"] == 2
    assert counts["rights"] == 1
    assert counts["facility_rights"] == 1
    assert counts["fund_units"] == 0
    assert counts["fund_identification_status"] == "unverified_no_trusted_yval_code"
    assert counts["unclassified_yval303_instruments"] == 2
    assert counts["other_instruments"] == 3


def test_confirmed_kazer3_tal_is_excluded_but_other_suffix3_is_retained():
    instruments = pd.DataFrame({
        "symbol": ["کاذر۳", "نماد3", "فولاد"],
        "yVal": [300, 300, 300],
    })
    regular, tal = split_tal_instruments(instruments)
    assert regular["symbol"].tolist() == ["نماد3", "فولاد"]
    assert tal["symbol"].tolist() == ["کاذر۳"]
    assert tal["tal_classification_source"].iloc[0] == "user_confirmed_symbol_override"
    counts = count_instrument_universes(instruments)
    assert counts["suffix3_candidates_observed"] == 2
    assert counts["suffix3_candidates_retained"] == 1
    assert counts["confirmed_tal_excluded"] == 1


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


def test_verified_trade_audit_restores_volume_expansion_after_conservative_initial_score():
    indicators = _complete_audit_indicators(150)
    conservative = score_latest_signal(indicators, excluded_rules={"volume_expansion"})
    result = {"ins_code": "123", "_indicators": indicators, **conservative}
    rows = [{"nTran": 1, "qTitTran": 150, "canceled": 0}]
    with patch("scanner.get_trade_history", return_value=rows):
        scanner.validate_trade_volume(result)
    verified = score_latest_signal(indicators)
    assert result["volume_audit_status"] == "verified"
    assert result["volume_rule_included"] is True
    assert result["score"] == verified["score"]
    assert result["available_points"] == verified["available_points"]
    assert result["signal_quality_score"] == verified["signal_quality_score"]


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


if __name__ == "__main__":
    test_prepare_valid_history_deduplicates_and_excludes_bad_rows()
    test_empty_history_returns_empty_result()
    test_trade_plan_uses_previous_twenty_sessions_and_calculates_r_targets()
    test_trade_plan_requires_sufficient_history_and_atr()
    test_write_reports_preserves_structured_json_candidates()
    test_tsetmc_asset_type_codes_keep_unclassified_303_separate_from_funds()
    test_confirmed_kazer3_tal_is_excluded_but_other_suffix3_is_retained()
    test_prune_indicator_cache_retains_only_top_ranked_frames()
    test_trade_history_audit_separates_valid_canceled_unknown_and_duplicates()
    test_volume_audit_retains_volume_rule_only_when_valid_rows_reconcile()
    test_volume_audit_excludes_volume_rule_when_canceled_volume_breaks_match()
    test_volume_audit_excludes_volume_rule_when_status_is_unknown()
    test_volume_audit_recalculates_signal_quality_after_excluding_volume()
    print("All scanner pipeline tests passed.")
