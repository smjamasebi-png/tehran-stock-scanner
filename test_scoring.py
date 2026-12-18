import pandas as pd

from data.scoring import (
    FAMILY_WEIGHTS, MAX_SCORE, add_volume_average, score_latest_signal,
)


def bullish_row():
    return pd.DataFrame([{
        "close": 120.0, "SMA_20": 110.0, "SMA_50": 100.0,
        "EMA_12": 115.0, "EMA_26": 108.0, "MACD_HIST": 2.0,
        "RSI_14": 60.0, "ICHIMOKU_CLOUD_A_NOW": 105.0,
        "ICHIMOKU_CLOUD_B_NOW": 107.0, "ICHIMOKU_TENKAN": 116.0,
        "ICHIMOKU_KIJUN": 109.0, "SUPERTREND_DIRECTION": 1,
        "SAR_DIRECTION": 1, "ADX_14": 25.0, "PLUS_DI_14": 30.0,
        "MINUS_DI_14": 12.0, "volume": 1500.0, "VOLUME_SMA_20": 1000.0,
        "CMF_20": 0.15, "ROC_12": 8.0,
        "ANCHORED_VWAP_60L": 110.0, "OBV": 5000.0, "OBV_EMA_20": 4000.0,
        "AD_LINE": 3000.0, "AD_LINE_EMA_20": 2500.0,
        "RELATIVE_VOLUME_20": 1.5, "MFI_14": 60.0,
        "BB_WIDTH_PERCENTILE_120": 0.2, "PULLBACK_QUALITY": 0.7,
        "STOCH_K": 65.0, "STOCH_D": 60.0, "CCI_20": 85.0, "WILLIAMS_R": -30.0,
    }])


def test_all_bullish_families_receive_a_high_but_not_automatic_maximum():
    result = score_latest_signal(bullish_row())
    assert result["ready"] is True
    assert 75 < result["score"] < 100
    assert result["available_points"] == MAX_SCORE
    assert result["rating"] == "strong"
    assert result["signal_quality_score"] != result["score"]
    assert result["signal_quality_calibration"] == "uncalibrated_not_probability"
    assert result["signal_quality_label"] in {"high_heuristic", "moderate_heuristic", "low_heuristic"}
    assert result["components"]["oscillator_consensus"] is not None
    assert all(result["family_scores"][name]["score"] < 100
               for name in ("trend", "momentum", "participation", "trend_strength"))
    assert sum(FAMILY_WEIGHTS.values()) == 100


def test_correlated_trend_indicators_are_capped_by_family():
    row = bullish_row()
    row.loc[0, "MACD_HIST"] = -1
    row.loc[0, "RSI_14"] = 40
    row.loc[0, "ROC_12"] = -3
    row.loc[0, "CMF_20"] = -0.1
    row.loc[0, "volume"] = 500
    row.loc[0, "ADX_14"] = 10
    result = score_latest_signal(row)
    assert 0 < result["family_scores"]["trend"]["score"] < 100
    assert result["family_scores"]["trend"]["weight"] == 40
    assert result["score"] < 75


def test_supertrend_and_sar_are_one_consensus_component():
    row = bullish_row()
    row.loc[0, "SAR_DIRECTION"] = -1
    result = score_latest_signal(row)
    assert result["components"]["trend_state_consensus"] == 0.5
    assert result["family_scores"]["trend"]["score"] < 100


def test_missing_indicators_are_not_counted_as_bearish():
    row = bullish_row()
    row.loc[0, "ICHIMOKU_CLOUD_A_NOW"] = float("nan")
    result = score_latest_signal(row)
    assert result["ready"] is True
    assert result["components"]["ichimoku_bullish"] is None
    assert result["family_scores"]["trend"]["components_available"] == 6


def test_excluded_volume_rule_does_not_exclude_other_participation_evidence():
    result = score_latest_signal(bullish_row(), excluded_rules={"volume_expansion"})
    assert result["family_scores"]["participation"]["available"] is True
    assert result["components"]["volume_expansion"] is None
    assert 0.5 < result["components"]["cmf_positive"] < 1.0


def test_insufficient_history_is_flagged():
    result = score_latest_signal(pd.DataFrame([{"close": 100.0, "volume": 1000.0}]))
    assert result["ready"] is False
    assert result["score"] is None
    assert result["rating"] == "insufficient_data"


def test_failed_breakout_reduces_signal_quality_not_raw_technical_score():
    row = bullish_row()
    row["FAILED_UPSIDE_BREAKOUT"] = True
    row["CONFIRMED_UPSIDE_BREAKOUT"] = False
    result = score_latest_signal(row)
    assert result["signal_quality_score"] < score_latest_signal(row.drop(columns=["FAILED_UPSIDE_BREAKOUT", "CONFIRMED_UPSIDE_BREAKOUT"]))["signal_quality_score"]
    assert result["score"] > result["signal_quality_score"]
    assert result["breakout_status"] == "failed_upside_breakout"
    assert result["signal_quality_calibration"] == "uncalibrated_not_probability"


def test_adx_direction_is_symmetric_around_neutral_and_strength_scales_it():
    row = bullish_row()
    bullish = score_latest_signal(row)["components"]["adx_trend_confirmed"]
    row.loc[0, "PLUS_DI_14"] = 12.0
    row.loc[0, "MINUS_DI_14"] = 30.0
    bearish = score_latest_signal(row)["components"]["adx_trend_confirmed"]
    assert bullish > 0.5
    assert bearish < 0.5
    assert abs((bullish - 0.5) - (0.5 - bearish)) < 1e-12

    row.loc[0, "ADX_14"] = 0.0
    neutral_strength = score_latest_signal(row)["components"]["adx_trend_confirmed"]
    assert neutral_strength == 0.5


def test_invalid_di_inputs_are_not_scored_as_neutral_or_bullish():
    row = bullish_row()
    row.loc[0, "PLUS_DI_14"] = -1.0
    result = score_latest_signal(row)
    assert result["components"]["adx_trend_confirmed"] is None


def test_pullback_quality_is_bounded_before_family_aggregation():
    row = bullish_row()
    row.loc[0, "PULLBACK_QUALITY"] = 4.0
    result = score_latest_signal(row)
    assert result["components"]["pullback_quality"] == 1.0
    assert 0.0 <= result["family_scores"]["trend"]["score"] <= 100.0


def test_component_coverage_is_weighted_by_actual_available_evidence():
    row = bullish_row()
    for column in ("close", "SMA_20", "SMA_50", "EMA_12", "EMA_26"):
        row.loc[0, column] = float("nan")
    result = score_latest_signal(row)
    expected_trend_coverage = 2 / 7
    assert result["family_scores"]["trend"]["coverage_fraction"] == round(expected_trend_coverage, 4)
    assert result["available_points"] < 100
    assert result["score_coverage_pct"] == result["available_points"]
    assert result["ready"] is False


def test_missing_core_family_evidence_fails_closed_even_when_other_families_are_complete():
    row = bullish_row()
    for column in (
        "close", "SMA_20", "SMA_50", "EMA_12", "EMA_26",
        "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW", "ICHIMOKU_TENKAN",
        "ICHIMOKU_KIJUN", "SUPERTREND_DIRECTION", "SAR_DIRECTION",
        "ANCHORED_VWAP_60L", "PULLBACK_QUALITY",
    ):
        row.loc[0, column] = float("nan")
    result = score_latest_signal(row)
    assert result["available_points"] >= 60
    assert result["core_family_coverage_passed"] is False
    assert result["ready"] is False
    assert result["score"] is None


def test_volume_average_uses_twenty_sessions():
    frame = pd.DataFrame({"volume": range(1, 26)})
    result = add_volume_average(frame)
    assert pd.isna(result.loc[18, "VOLUME_SMA_20"])
    assert result.loc[19, "VOLUME_SMA_20"] == 10.5
    assert result.loc[24, "VOLUME_SMA_20"] == 15.5


if __name__ == "__main__":
    for test in (
        test_all_bullish_families_receive_a_high_but_not_automatic_maximum,
        test_correlated_trend_indicators_are_capped_by_family,
        test_supertrend_and_sar_are_one_consensus_component,
        test_missing_indicators_are_not_counted_as_bearish,
        test_excluded_volume_rule_does_not_exclude_other_participation_evidence,
        test_insufficient_history_is_flagged,
        test_volume_average_uses_twenty_sessions,
        test_failed_breakout_reduces_signal_quality_not_raw_technical_score,
    ):
        test()
    print("All grouped technical scoring tests passed.")
