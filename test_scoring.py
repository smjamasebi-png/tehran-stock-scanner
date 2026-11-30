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
    }])


def test_all_bullish_rules_score_maximum():
    result = score_latest_signal(bullish_row())
    assert result["ready"] is True
    assert result["points"] == MAX_SCORE
    assert result["available_points"] == MAX_SCORE
    assert result["score"] == 100.0
    assert result["rating"] == "strong"


def test_bearish_directions_do_not_receive_points():
    row = bullish_row()
    row.loc[0, "SUPERTREND_DIRECTION"] = -1
    row.loc[0, "SAR_DIRECTION"] = -1
    result = score_latest_signal(row)
    assert result["points"] == MAX_SCORE - 20
    assert result["rating"] == "strong"
    assert result["score"] == 80.0


def test_missing_indicators_are_not_counted_as_bearish():
    row = bullish_row()
    row.loc[0, "ICHIMOKU_CLOUD_A_NOW"] = float("nan")
    result = score_latest_signal(row)
    assert result["ready"] is True
    assert "above_ichimoku_cloud" in result["unavailable"]
    assert result["available_points"] == MAX_SCORE - 12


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
    test_all_bullish_rules_score_maximum()
    test_bearish_directions_do_not_receive_points()
    test_missing_indicators_are_not_counted_as_bearish()
    test_insufficient_history_is_flagged()
    test_volume_average_uses_twenty_sessions()
    print("All technical scoring tests passed.")
