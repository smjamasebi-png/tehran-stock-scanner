import numpy as np
import pandas as pd

from data.advanced_analysis import (
    classify_market_regime, market_breadth, multi_timeframe_trend, relative_strength,
    risk_diagnostics, volume_profile, _valid_ohlcv,
)


def history(n=320, start=20250102, drift=0.4):
    dates = pd.bdate_range("2025-01-02", periods=n)
    close = 100 + np.arange(n) * drift + np.sin(np.arange(n) / 5)
    return pd.DataFrame({
        "date": dates.strftime("%Y%m%d").astype(int),
        "open": close - 0.2, "high": close + 1,
        "low": close - 1, "close": close,
        "volume": 1000 + np.arange(n) * 3,
    })


def test_multitimeframe_returns_completed_weekly_and_monthly_trends():
    result = multi_timeframe_trend(history(520))
    assert result["status"] == "ok"
    assert result["weekly"]["trend"] == "bullish"
    assert result["monthly"]["trend"] == "bullish"


def test_volume_profile_is_explicitly_approximate_and_ordered():
    result = volume_profile(history())
    assert result["status"] == "ok"
    assert "approximation" in result["method"]
    assert result["value_area_low"] <= result["poc"] <= result["value_area_high"]


def test_relative_strength_requires_explicit_benchmark_and_compares_aligned_dates():
    stock = history(drift=0.8)
    benchmark = history(drift=0.2)[["date", "close"]]
    result = relative_strength(stock, benchmark, windows=(20, 60))
    assert result["status"] == "ok"
    assert result["windows"]["20"]["excess_return_pct"] > 0
    assert relative_strength(stock, None)["status"] == "benchmark_unavailable"


def test_market_breadth_uses_only_valid_price_pairs():
    frame = pd.DataFrame({"close": [11, 9, 10, 0], "previous_close": [10, 10, 10, 8]})
    result = market_breadth(frame)
    assert result["valid_instruments"] == 3
    assert result["advancers"] == 1
    assert result["decliners"] == 1
    assert result["unchanged"] == 1


def test_risk_diagnostics_are_finite_and_labeled():
    result = risk_diagnostics(history())
    assert result["status"] == "ok"
    assert result["annualized_volatility_pct"] >= 0
    assert result["atr14_pct"] > 0


def test_market_breadth_reports_industry_sector_groups():
    frame = pd.DataFrame({
        "close": [11, 9, 10, 12], "previous_close": [10, 10, 10, 10],
        "csv": ["27", "27", "28", "28"],
    })
    result = market_breadth(frame)
    assert result["sector_breadth"]["27"]["advancers"] == 1
    assert result["sector_breadth"]["28"]["advancers"] == 1
    assert result["sector_breadth"]["28"]["unchanged"] == 1



def test_market_regime_requires_breadth_and_confirms_with_index_direction():
    breadth = {"status": "ok", "advance_pct": 68.0}
    benchmarks = {
        "tedpix": {"status": "available", "return_20d_pct": 4.2},
        "equal_weighted": {"status": "available", "return_20d_pct": 2.1},
    }
    assert classify_market_regime(breadth, benchmarks)["label"] == "bullish"
    assert classify_market_regime(
        {"status": "ok", "advance_pct": 32.0},
        {"tedpix": {"status": "available", "return_20d_pct": -3.0}},
    )["label"] == "bearish"
    assert classify_market_regime({"status": "unavailable"})["label"] == "unknown"


def test_valid_ohlcv_avoids_sort_for_already_ordered_history(monkeypatch):
    frame = history(80)

    def unexpected_sort(*args, **kwargs):
        raise AssertionError("sorted input should not invoke sort_values")

    monkeypatch.setattr(pd.DataFrame, "sort_values", unexpected_sort)
    result = _valid_ohlcv(frame)
    assert result["date"].is_monotonic_increasing
    assert len(result) == len(frame)


def test_valid_ohlcv_sorts_unordered_history():
    frame = history(80).sample(frac=1, random_state=7)
    result = _valid_ohlcv(frame)
    assert result["date"].is_monotonic_increasing
    assert result["date"].is_unique
