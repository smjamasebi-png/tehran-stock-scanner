import pandas as pd

from data.scoring import MAX_SCORE, add_volume_average, score_latest_signal


def bullish_row():
    return pd.DataFrame([{
        "close": 120.0,
        "SMA_20": 110.0,
        "SMA_50": 100.0,
        "EMA_12": 115.0,
        "EMA_26": 108.0,
        "MACD_HIST": 2.0,
        "ROC_12": 7.0,
        "RSI_14": 60.0,
        "ICHIMOKU_CLOUD_A_NOW": 105.0,
        "ICHIMOKU_CLOUD_B_NOW": 107.0,
        "ICHIMOKU_TENKAN": 116.0,
        "ICHIMOKU_KIJUN": 109.0,
        "SUPERTREND_DIRECTION": 1,
        "SAR_DIRECTION": 1,
        "ADX_14": 25.0,
        "PLUS_DI_14": 30.0,
        "MINUS_DI_14": 12.0,
        "volume": 1500.0,
        "VOLUME_SMA_20": 1000.0,
        "MFI_14": 62.0,
        "CMF_20": 0.08,
        "OBV": 15000.0,
        "OBV_EMA_20": 12000.0,
    }])


def test_grouped_bullish_score_is_ready_and_bounded():
    result = score_latest_signal(bullish_row())
    assert result["ready"] is True
    assert result["available_points"] == MAX_SCORE
    assert 75.0 < result["score"] < 100.0
    assert result["rating"] == "strong"
    assert set(result["family_scores"]) == {
        "trend", "momentum", "ichimoku", "trend_quality", "volume_confirmation"
    }
    assert result["scoring_method"] == "graded_decorrelated_families_v2"


def test_bearish_trend_quality_reduces_score_without_duplicate_penalty():
    bullish = score_latest_signal(bullish_row())
    row = bullish_row()
    row.loc[0, "SUPERTREND_DIRECTION"] = -1
    row.loc[0, "SAR_DIRECTION"] = -1
    bearish = score_latest_signal(row)
    assert bearish["score"] < bullish["score"]
    assert bearish["family_scores"]["trend"] == bullish["family_scores"]["trend"]
    assert bearish["family_scores"]["trend_quality"] < bullish["family_scores"]["trend_quality"]


def test_missing_family_inputs_reduce_coverage_not_bearish_score():
    row = bullish_row()
    row.loc[0, ["ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW",
                "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN"]] = float("nan")
    result = score_latest_signal(row)
    assert result["ready"] is True
    assert result["family_scores"]["ichimoku"] is None
    assert "ichimoku" in result["unavailable"]
    assert result["available_points"] == MAX_SCORE - 15.0


def test_excluding_unverified_volume_removes_only_volume_expansion_component():
    row = bullish_row()
    included = score_latest_signal(row)
    excluded = score_latest_signal(row, excluded_rules={"volume_expansion"})
    assert included["ready"] is True and excluded["ready"] is True
    assert excluded["available_points"] == included["available_points"]
    assert excluded["family_scores"]["volume_confirmation"] < included["family_scores"]["volume_confirmation"]


def test_insufficient_history_is_flagged():
    row = pd.DataFrame([{"close": 100.0, "volume": 1000.0}])
    result = score_latest_signal(row)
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
    test_grouped_bullish_score_is_ready_and_bounded()
    test_bearish_trend_quality_reduces_score_without_duplicate_penalty()
    test_missing_family_inputs_reduce_coverage_not_bearish_score()
    test_excluding_unverified_volume_removes_only_volume_expansion_component()
    test_insufficient_history_is_flagged()
    test_volume_average_uses_twenty_sessions()
    print("All grouped technical scoring tests passed.")
