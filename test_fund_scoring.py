"""Deterministic tests for the separate fund-unit scorer."""
import numpy as np
import pandas as pd

from data.fund_scoring import score_fund_history


def test_fund_scorer_returns_price_and_risk_metrics():
    n = 100
    close = np.linspace(100, 145, n)
    history = pd.DataFrame({
        "date": np.arange(14000101, 14000101 + n),
        "close": close,
        "volume": np.full(n, 2_000_000.0),
    })
    result = score_fund_history(history)
    assert result["ready"] is True
    assert 0 <= result["score"] <= 100
    assert result["return_20d_pct"] > 0
    assert result["return_60d_pct"] > 0
    assert result["nav_status"] == "not_included_no_verified_nav_feed"
    assert sum(result["components"].values()) == result["score"]


def test_fund_scorer_rejects_short_history():
    history = pd.DataFrame({
        "date": range(10), "close": [100.0] * 10, "volume": [1000.0] * 10
    })
    result = score_fund_history(history)
    assert result["ready"] is False
    assert result["rating"] == "insufficient_data"


def test_fund_scorer_deduplicates_dates_and_handles_bad_rows():
    history = pd.DataFrame({
        "date": [1, 2, 2, 3, 4],
        "close": [100, 101, 102, 0, 103],
        "volume": [1000, 1000, 1000, 1000, -1],
    })
    result = score_fund_history(history)
    assert result["ready"] is False
    assert result["history_records"] == 2


if __name__ == "__main__":
    test_fund_scorer_returns_price_and_risk_metrics()
    test_fund_scorer_rejects_short_history()
    test_fund_scorer_deduplicates_dates_and_handles_bad_rows()
    print("Fund scorer tests: PASSED")
