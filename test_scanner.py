import pandas as pd
from unittest.mock import patch

from scanner import prepare_valid_history, validate_trade_volume
from data.scoring import score_latest_signal


def test_prepare_valid_history_deduplicates_and_excludes_bad_rows():
    raw = pd.DataFrame([
        {"date": 20260101, "close": 100, "last": 100, "high": 105, "low": 95, "volume": 1000},
        {"date": 20260102, "close": 102, "last": 102, "high": 106, "low": 98, "volume": 1200},
        # Duplicate date: existing keep-last reconciliation must retain this row.
        {"date": 20260102, "close": 103, "last": 103, "high": 107, "low": 99, "volume": 1300},
        # Invalid OHLC range.
        {"date": 20260103, "close": 110, "last": 110, "high": 108, "low": 100, "volume": 1400},
        # Zero volume must not be used as a signal.
        {"date": 20260104, "close": 104, "last": 104, "high": 108, "low": 100, "volume": 0},
    ])

    cleaned, audit = prepare_valid_history(raw)

    assert cleaned["date"].tolist() == [20260101, 20260102]
    assert cleaned.iloc[-1]["close"] == 103
    assert audit["duplicate_dates"] == 1
    assert audit["usable_records"] == 2
    assert audit["excluded_records_after_validation"] == 2


def test_empty_history_returns_empty_result():
    cleaned, audit = prepare_valid_history(pd.DataFrame())
    assert cleaned.empty
    assert audit["records"] == 0


def _complete_indicator_frame(daily_volume=150):
    return pd.DataFrame([{
        "date": 20261129,
        "close": 110, "SMA_20": 100, "SMA_50": 95,
        "EMA_12": 105, "EMA_26": 100, "MACD_HIST": 2,
        "RSI_14": 60, "ICHIMOKU_CLOUD_A_NOW": 100,
        "ICHIMOKU_CLOUD_B_NOW": 98, "ICHIMOKU_TENKAN": 105,
        "ICHIMOKU_KIJUN": 100, "SUPERTREND_DIRECTION": 1,
        "SAR_DIRECTION": 1, "ADX_14": 25, "PLUS_DI_14": 30,
        "MINUS_DI_14": 15, "volume": daily_volume,
        "VOLUME_SMA_20": 100,
    }])


def test_volume_audit_keeps_volume_rule_when_trade_volume_reconciles():
    indicators = _complete_indicator_frame(150)
    initial = score_latest_signal(indicators)
    result = {
        "ins_code": "12345", "_indicators": indicators,
        **initial,
    }
    rows = [{"qTitTran": 150, "canceled": 0}]
    with patch("scanner.get_trade_history", return_value=rows):
        validate_trade_volume(result)

    assert result["volume_audit_status"] == "verified"
    assert result["volume_rule_included"] is True
    assert result["score"] == initial["score"]
    assert result["volume_audit"]["valid_volume_matches_daily"] is True


def test_volume_audit_excludes_volume_rule_on_mismatch():
    indicators = _complete_indicator_frame(150)
    initial = score_latest_signal(indicators)
    result = {
        "ins_code": "12345", "_indicators": indicators,
        **initial,
    }
    rows = [{"qTitTran": 120, "canceled": 0}]
    with patch("scanner.get_trade_history", return_value=rows):
        validate_trade_volume(result)

    assert result["volume_audit_status"] == "unverified"
    assert result["volume_rule_included"] is False
    assert "volume_expansion" in result["unavailable"]
    assert result["available_points"] == initial["available_points"] - 8


def test_volume_audit_excludes_volume_rule_when_status_is_unknown():
    indicators = _complete_indicator_frame(150)
    initial = score_latest_signal(indicators)
    result = {
        "ins_code": "12345", "_indicators": indicators,
        **initial,
    }
    rows = [{"qTitTran": 150}]
    with patch("scanner.get_trade_history", return_value=rows):
        validate_trade_volume(result)

    assert result["volume_audit_status"] == "unverified"
    assert result["volume_rule_included"] is False
    assert "volume_expansion" in result["unavailable"]


if __name__ == "__main__":
    test_prepare_valid_history_deduplicates_and_excludes_bad_rows()
    test_empty_history_returns_empty_result()
    test_volume_audit_keeps_volume_rule_when_trade_volume_reconciles()
    test_volume_audit_excludes_volume_rule_on_mismatch()
    test_volume_audit_excludes_volume_rule_when_status_is_unknown()
    print("All scanner pipeline tests passed.")
