import pandas as pd

from scanner import prepare_valid_history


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


if __name__ == "__main__":
    test_prepare_valid_history_deduplicates_and_excludes_bad_rows()
    test_empty_history_returns_empty_result()
    print("All scanner pipeline tests passed.")
