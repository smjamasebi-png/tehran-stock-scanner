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
    }])


def test_all_bullish_families_receive_a_high_but_not_automatic_maximum():
    result = score_latest_signal(bullish_row())
    assert result["ready"] is True
    assert 75 < result["score"] < 100
    assert result["available_points"] == MAX_SCORE
    assert result["rating"] == "strong"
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
    assert result["family_scores"]["trend"]["components_available"] == 4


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
    ):
        test()
    print("All grouped technical scoring tests passed.")
