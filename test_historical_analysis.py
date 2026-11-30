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
        {"date": 20250103, "close": 450, "price_yesterday": 450},
        {"date": 20250104, "close": 460, "price_yesterday": 450},
    ])
    events = {
        "price_adjustments": [{
            "dEven": 20250102, "pClosing": 900, "pClosingNotAdjusted": 1000,
        }],
        "share_changes": [
            {"dEven": 20250103, "numberOfShareOld": 1000000, "numberOfShareNew": 2000000},
            {"dEven": 20250103, "numberOfShareOld": 1000000, "numberOfShareNew": 2000000},
        ],
    }
    adjusted, audit = apply_inferred_price_adjustments(frame, events)
    assert adjusted["close"].tolist() == [450, 450, 450, 460]
    assert audit["price_adjustment_events"] == 1
    assert audit["share_change_events"] == 1
    assert audit["inferred_reference_breaks"] == 0
    assert audit["event_count"] == 2
    assert audit["status"] == "tsetmc_events_applied_source_unverified"
