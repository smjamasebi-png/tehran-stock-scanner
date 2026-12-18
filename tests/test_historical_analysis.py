import numpy as np
import pandas as pd

from data.historical_analysis import analyze_history_horizons, apply_inferred_price_adjustments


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
    assert "lower_channel_now" not in result["channels"]["20y"]
    assert result["horizons"]["1w"]["available"] is True


def test_horizon_diagnostics_do_not_require_full_indicator_scoring():
    result = analyze_history_horizons(_history(300))
    assert result["horizons"]["3m"]["score_status"] == "diagnostic_only_no_repeated_indicator_scoring"
    assert result["calculation_method"] == "single_pass_window_diagnostics_plus_six_regression_channels"



def test_provider_price_adjustment_is_applied_to_pre_event_ohlc_and_remains_unverified():
    history = pd.DataFrame({
        "date": [20260101, 20260102, 20260103],
        "open": [198.0, 99.0, 104.0],
        "high": [202.0, 101.0, 106.0],
        "low": [196.0, 98.0, 103.0],
        "last": [200.0, 100.0, 105.0],
        "close": [200.0, 100.0, 105.0],
        "price_yesterday": [198.0, 100.0, 100.0],
        "volume": [1000.0, 1200.0, 1300.0],
    })
    events = {
        "price_adjustments": [{
            "dEven": 20260102,
            "pClosing": 100.0,
            "pClosingNotAdjusted": 200.0,
        }],
        "share_changes": [],
    }

    adjusted, audit = apply_inferred_price_adjustments(history, events)

    assert adjusted.loc[0, "close"] == 100.0
    assert adjusted.loc[0, "open"] == 99.0
    assert adjusted.loc[0, "high"] == 101.0
    assert adjusted.loc[0, "low"] == 98.0
    assert adjusted.loc[1, "close"] == 100.0
    assert audit["status"] == "tsetmc_events_applied_source_unverified"
    assert audit["adjustment_verification_status"] == "unverified_provider_events_and_or_reference_inference"
    assert audit["independent_total_return_series_available"] is False


def test_price_yesterday_reference_break_is_adjusted_but_not_certified():
    history = pd.DataFrame({
        "date": [20260101, 20260102, 20260103],
        "open": [198.0, 99.0, 104.0],
        "high": [202.0, 101.0, 106.0],
        "low": [196.0, 98.0, 103.0],
        "last": [200.0, 100.0, 105.0],
        "close": [200.0, 100.0, 105.0],
        "price_yesterday": [198.0, 100.0, 100.0],
        "volume": [1000.0, 1200.0, 1300.0],
    })

    adjusted, audit = apply_inferred_price_adjustments(history, {})

    assert adjusted.loc[0, "close"] == 100.0
    assert adjusted.loc[1, "close"] == 100.0
    assert audit["inferred_reference_breaks"] == 1
    assert audit["adjustment_verification_status"] == "unverified_provider_events_and_or_reference_inference"



def test_as_of_adjustment_excludes_future_corporate_actions_and_future_bars():
    history = pd.DataFrame({
        "date": [20260101, 20260102, 20260103],
        "open": [198.0, 99.0, 104.0],
        "high": [202.0, 101.0, 106.0],
        "low": [196.0, 98.0, 103.0],
        "last": [200.0, 100.0, 105.0],
        "close": [200.0, 100.0, 105.0],
        "price_yesterday": [198.0, 100.0, 100.0],
        "volume": [1000.0, 1200.0, 1300.0],
    })
    events = {
        "price_adjustments": [{
            "dEven": 20260102,
            "pClosing": 100.0,
            "pClosingNotAdjusted": 200.0,
        }],
        "share_changes": [],
    }

    before_event, before_audit = apply_inferred_price_adjustments(
        history, events, as_of_date=20260101
    )
    after_event, after_audit = apply_inferred_price_adjustments(
        history, events, as_of_date=20260102
    )

    assert before_event["date"].tolist() == [20260101]
    assert before_event.loc[0, "close"] == 200.0
    assert before_audit["event_count"] == 0
    assert before_audit["as_of_date"] == 20260101
    assert before_audit["temporal_scope"] == "history_and_events_truncated_to_as_of_date"

    assert after_event["date"].tolist() == [20260101, 20260102]
    assert after_event.loc[0, "close"] == 100.0
    assert after_event.loc[1, "close"] == 100.0
    assert after_audit["event_count"] == 1
    assert after_audit["as_of_date"] == 20260102


def test_as_of_adjustment_does_not_infer_reference_breaks_from_future_sessions():
    history = pd.DataFrame({
        "date": [20260101, 20260102, 20260103],
        "open": [198.0, 99.0, 104.0],
        "high": [202.0, 101.0, 106.0],
        "low": [196.0, 98.0, 103.0],
        "last": [200.0, 100.0, 105.0],
        "close": [200.0, 100.0, 105.0],
        "price_yesterday": [198.0, 100.0, 100.0],
        "volume": [1000.0, 1200.0, 1300.0],
    })

    adjusted, audit = apply_inferred_price_adjustments(
        history, {}, as_of_date=20260101
    )

    assert adjusted["date"].tolist() == [20260101]
    assert adjusted.loc[0, "close"] == 200.0
    assert audit["inferred_reference_breaks"] == 0
    assert audit["as_of_date"] == 20260101


def test_as_of_adjustment_rejects_invalid_cutoff():
    history = _history(3)
    try:
        apply_inferred_price_adjustments(history, {}, as_of_date="not-a-date")
    except ValueError as exc:
        assert "as_of_date" in str(exc)
    else:
        raise AssertionError("invalid as_of_date must be rejected")
