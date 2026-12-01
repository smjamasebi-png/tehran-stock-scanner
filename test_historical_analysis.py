import numpy as np
import pandas as pd

from data.historical_analysis import (
    analyze_history_horizons,
    apply_inferred_price_adjustments,
)


def test_reference_price_break_back_adjusts_only_prior_rows():
    frame = pd.DataFrame([
        {"date": 20250101, "open": 990, "high": 1010, "low": 980, "last": 1000, "close": 1000, "volume": 1000, "price_yesterday": np.nan},
        {"date": 20250102, "open": 500, "high": 510, "low": 490, "last": 505, "close": 500, "volume": 2000, "price_yesterday": 500},
        {"date": 20250103, "open": 505, "high": 520, "low": 500, "last": 510, "close": 510, "volume": 2100, "price_yesterday": 500},
    ])
    adjusted, audit = apply_inferred_price_adjustments(frame)
    assert adjusted.loc[0, "close"] == 500
    assert adjusted.loc[1, "close"] == 500
    assert adjusted.loc[2, "close"] == 510
    assert adjusted.loc[0, "raw_close"] == 1000
    assert adjusted.loc[0, "adjustment_factor_inferred"] == 0.5
    assert audit["event_count"] == 1
    assert audit["status"] == "inferred_adjustments_applied_unverified"


def test_no_reference_break_is_still_not_claimed_officially_verified():
    frame = pd.DataFrame([
        {"date": 20250101, "close": 1000, "price_yesterday": np.nan},
        {"date": 20250102, "close": 1010, "price_yesterday": 1000},
    ])
    adjusted, audit = apply_inferred_price_adjustments(frame)
    assert adjusted["close"].tolist() == [1000, 1010]
    assert audit["event_count"] == 0
    assert audit["status"] == "no_reference_break_detected_unverified"


def test_horizon_report_shows_real_record_coverage_without_inventing_years():
    dates = pd.bdate_range("2022-01-03", periods=900)
    frame = pd.DataFrame({
        "date": dates.strftime("%Y%m%d").astype(int),
        "close": np.linspace(100, 200, len(dates)),
        "last": np.linspace(100, 200, len(dates)),
        "open": np.linspace(99, 199, len(dates)),
        "high": np.linspace(102, 202, len(dates)),
        "low": np.linspace(98, 198, len(dates)),
        "volume": np.full(len(dates), 100000),
    })
    result = analyze_history_horizons(frame, minimum_records=10000)
    assert result["total_records"] == 900
    assert result["calendar_years_available"] > 3
    assert result["horizons"]["3m"]["records"] < result["horizons"]["1y"]["records"]
    assert result["horizons"]["5y"]["records"] == 900
    assert result["horizons"]["5y"]["available"] is False



def test_tsetmc_price_adjustment_and_share_change_events_are_combined_once():
    frame = pd.DataFrame([
        {"date": 20250101, "close": 1000, "price_yesterday": np.nan},
        {"date": 20250102, "close": 900, "price_yesterday": 900},
        {"date": 20250120, "close": 450, "price_yesterday": 450},
        {"date": 20250121, "close": 460, "price_yesterday": 450},
    ])
    events = {
        "price_adjustments": [{
            "dEven": 20250102, "pClosing": 900, "pClosingNotAdjusted": 1000,
        }],
        "share_changes": [
            {"dEven": 20250120, "numberOfShareOld": 1000000, "numberOfShareNew": 2000000},
            {"dEven": 20250120, "numberOfShareOld": 1000000, "numberOfShareNew": 2000000},
        ],
    }
    adjusted, audit = apply_inferred_price_adjustments(frame, events)
    assert adjusted["close"].tolist() == [450, 450, 450, 460]
    assert audit["price_adjustment_events"] == 1
    assert audit["share_change_events"] == 1
    assert audit["inferred_reference_breaks"] == 0
    assert audit["event_count"] == 2
    assert audit["status"] == "tsetmc_events_applied_source_unverified"



def test_adjustment_audit_cross_checks_close_outliers_against_events():
    from data.historical_analysis import apply_inferred_price_adjustments

    frame = pd.DataFrame({
        "date": [20260101, 20260102, 20260103],
        "open": [100.0, 100.0, 50.0],
        "high": [102.0, 102.0, 52.0],
        "low": [98.0, 98.0, 48.0],
        "last": [100.0, 101.0, 50.0],
        "close": [100.0, 110.0, 50.0],
        "volume": [1000.0, 1200.0, 1300.0],
        "price_yesterday": [100.0, 100.0, 50.0],
    })
    events = {
        "price_adjustments": [{
            "dEven": 20260103, "pClosing": 50.0, "pClosingNotAdjusted": 100.0
        }],
        "share_changes": [],
    }
    _, audit = apply_inferred_price_adjustments(frame, events)
    assert audit["raw_close_outside_range_records"] == 1
    assert audit["raw_close_outside_range_nonzero_volume_records"] == 1
    assert audit["raw_close_outside_range_last_inside_records"] == 1
    assert audit["raw_close_outside_range_event_nearby_7d"] == 1
    assert audit["event_crosscheck_status"] == "correlated_unverified"


def test_adjustment_audit_reports_missing_raw_ohlc_columns():
    frame = pd.DataFrame([
        {"date": 20250101, "close": 1000, "price_yesterday": np.nan, "volume": 1000},
        {"date": 20250102, "close": 1010, "price_yesterday": 1000, "volume": 1200},
    ])
    _, audit = apply_inferred_price_adjustments(frame)
    assert audit["raw_price_audit_status"] == "partial_missing_source_columns"
    assert set(audit["missing_raw_price_columns"]) == {"open", "high", "low", "last"}
    assert audit["adjustment_verification_status"] == "unverified_provider_events_and_or_reference_inference"
    assert audit["independent_total_return_series_available"] is False


def _synthetic_long_history(sessions=5200):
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


def test_multi_horizon_report_includes_week_month_and_twenty_year_channel():
    result = analyze_history_horizons(
        _synthetic_long_history(),
        adjustment_status="test_unverified",
    )
    assert result["horizons"]["1w"]["available"] is True
    assert result["horizons"]["1m"]["available"] is True
    assert result["horizons"]["20y"]["available"] is True
    assert result["channels"]["20y"]["status"] == "calculated"
    assert result["channels"]["20y"]["direction"] in {"ascending", "descending", "sideways"}
    assert result["channels"]["20y"]["adjustment_status"] == "test_unverified"


def test_twenty_year_channel_is_withheld_when_history_is_too_short():
    result = analyze_history_horizons(_synthetic_long_history(1000))
    channel = result["channels"]["20y"]
    assert channel["status"] == "insufficient_history"
    assert "lower_channel_now" not in channel
    assert result["horizons"]["1w"]["available"] is True


def test_horizon_diagnostics_do_not_repeat_full_indicator_scoring():
    result = analyze_history_horizons(_synthetic_long_history(300))
    assert result["horizons"]["3m"]["score_status"] == "diagnostic_only_no_repeated_indicator_scoring"
    assert result["calculation_method"] == "single_pass_window_diagnostics_plus_six_regression_channels"


if __name__ == "__main__":
    test_reference_price_break_back_adjusts_only_prior_rows()
    test_no_reference_break_is_still_not_claimed_officially_verified()
    test_horizon_report_shows_real_record_coverage_without_inventing_years()
    test_tsetmc_price_adjustment_and_share_change_events_are_combined_once()
    test_adjustment_audit_cross_checks_close_outliers_against_events()
    test_adjustment_audit_reports_missing_raw_ohlc_columns()
    test_multi_horizon_report_includes_week_month_and_twenty_year_channel()
    test_twenty_year_channel_is_withheld_when_history_is_too_short()
    test_horizon_diagnostics_do_not_repeat_full_indicator_scoring()
    print("All historical analysis tests passed.")
