import numpy as np
import pandas as pd

from data.historical_analysis import analyze_history_horizons


def _history(sessions: int) -> pd.DataFrame:
    dates = pd.bdate_range("2000-01-03", periods=sessions)
    x = np.arange(sessions, dtype=float)
    close = 100.0 * np.exp(0.00025 * x + 0.025 * np.sin(x / 35.0))
    return pd.DataFrame({
        "date": dates.strftime("%Y%m%d").astype(int),
        "open": close * 0.999,
        "high": close * 1.01,
        "low": close * 0.99,
        "last": close,
        "close": close,
        "volume": np.full(sessions, 100000.0),
    })


def test_horizon_diagnostics_include_short_and_long_windows():
    result = analyze_history_horizons(
        _history(5200),
        adjustment_status="test_unverified",
    )
    assert result["status"] == "ok"
    assert result["horizons"]["1w"]["available"] is True
    assert result["horizons"]["1m"]["available"] is True
    assert result["horizons"]["20y"]["available"] is True
    assert result["channels"]["20y"]["status"] == "calculated"
    assert result["channels"]["20y"]["direction"] in {"ascending", "descending", "sideways"}
    assert result["channels"]["20y"]["adjustment_status"] == "test_unverified"


def test_twenty_year_channel_is_not_fabricated_for_short_history():
    result = analyze_history_horizons(_history(1000))
    assert result["channels"]["20y"]["status"] == "insufficient_history"
    assert result["channels"]["20y"]["lower_channel_now"] if "lower_channel_now" in result["channels"]["20y"] else True
    assert result["horizons"]["1w"]["available"] is True


def test_horizon_diagnostics_do_not_require_full_indicator_scoring():
    result = analyze_history_horizons(_history(300))
    assert result["horizons"]["3m"]["score_status"] == "diagnostic_only_no_repeated_indicator_scoring"
    assert result["calculation_method"] == "single_pass_window_diagnostics_plus_six_regression_channels"
