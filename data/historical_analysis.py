"""Multi-horizon history diagnostics and conservative corporate-action adjustment.

TSETMC's priceYesterday is used to infer reference-price discontinuities.
This is a diagnostic adjustment, not an exchange-certified adjusted-price feed.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


HORIZONS_DAYS = {
    "1w": 7, "1m": 30, "3m": 92, "6m": 183,
    "1y": 365, "3y": 1095, "5y": 1825, "10y": 3650,
    "15y": 5475, "20y": 7300,
}
CHANNEL_HORIZONS_YEARS = (1, 3, 5, 10, 15, 20)
PRICE_COLUMNS = ("open", "high", "low", "last", "close")


def apply_inferred_price_adjustments(
    history: pd.DataFrame,
    corporate_events: dict | None = None,
    *,
    as_of_date: int | str | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Apply event adjustments using only observations and events known by an optional cutoff.

    When as_of_date is supplied, history is truncated to that session and
    provider events after that session are excluded. This is a safe primitive
    for point-in-time predictors; callers must explicitly pass the cutoff.

    PriceAdjustList supplies pClosing/pClosingNotAdjusted ratios (dividend and
    other price-adjustment records); share-change events supply old/new share
    count ratios. Duplicate share events within seven days of a price-adjust
    event are skipped to avoid double counting. TSETMC event coverage is not
    certified complete, so source-reported events remain labelled unverified.
    """
    if history is None or history.empty:
        return pd.DataFrame() if history is None else history.copy(), {
            "status": "unavailable", "events": [], "event_count": 0
        }

    data = history.copy().sort_values("date").reset_index(drop=True)
    cutoff = None
    if as_of_date is not None:
        try:
            cutoff = int(as_of_date)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("as_of_date must be a positive YYYYMMDD integer") from exc
        if cutoff <= 0:
            raise ValueError("as_of_date must be a positive YYYYMMDD integer")
        numeric_dates = pd.to_numeric(data["date"], errors="coerce")
        data = data.loc[numeric_dates.le(cutoff)].copy().reset_index(drop=True)
        if data.empty:
            return data, {
                "status": "unavailable_as_of_cutoff",
                "as_of_date": cutoff,
                "events": [],
                "event_count": 0,
            }
    for col in PRICE_COLUMNS:
        if col in data.columns:
            data[f"raw_{col}"] = pd.to_numeric(data[col], errors="coerce")

    raw_dates = pd.to_numeric(data["date"], errors="coerce")
    factors = [1.0] * len(data)
    applied_events = []
    price_dates = set()
    event_bundle = corporate_events if isinstance(corporate_events, dict) else {}
    price_rows = event_bundle.get("price_adjustments", []) or []
    share_rows = event_bundle.get("share_changes", []) or []

    def as_positive(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if pd.notna(number) and number > 0 else None

    for row in price_rows:
        try:
            event_date = int(row.get("dEven"))
            if cutoff is not None and event_date > cutoff:
                continue
            adjusted = as_positive(row.get("pClosing"))
            unadjusted = as_positive(row.get("pClosingNotAdjusted"))
            ratio = adjusted / unadjusted if adjusted and unadjusted else None
        except (TypeError, ValueError):
            continue
        if ratio is None or ratio < 0.2 or ratio > 5.0:
            continue
        price_dates.add(event_date)
        applied_events.append({
            "date": event_date, "ratio": ratio,
            "source": "tsetmc_price_adjustment",
            "status": "source_reported_unverified",
        })

    seen_share_events = set()
    for row in share_rows:
        try:
            event_date = int(row.get("dEven"))
            if cutoff is not None and event_date > cutoff:
                continue
            old_shares = as_positive(row.get("numberOfShareOld"))
            new_shares = as_positive(row.get("numberOfShareNew"))
            ratio = old_shares / new_shares if old_shares and new_shares else None
        except (TypeError, ValueError):
            continue
        key = (event_date, old_shares, new_shares)
        if key in seen_share_events:
            continue
        seen_share_events.add(key)
        if ratio is None or ratio < 0.2 or ratio > 5.0:
            continue
        if any(abs(event_date - price_date) <= 7 for price_date in price_dates):
            continue
        applied_events.append({
            "date": event_date, "ratio": ratio,
            "source": "tsetmc_share_change",
            "status": "source_reported_unverified",
        })

    # Apply each event only to observations preceding its effective date.
    for event in applied_events:
        for index, observed_date in enumerate(raw_dates):
            if pd.notna(observed_date) and int(observed_date) < event["date"]:
                factors[index] *= event["ratio"]

    # Reference-price discontinuity fallback, but do not double count a date
    # already covered by an event feed within a seven-day tolerance.
    inferred_events = []
    if "price_yesterday" in data.columns and "raw_close" in data.columns:
        reference = pd.to_numeric(data["price_yesterday"], errors="coerce")
        close = pd.to_numeric(data["raw_close"], errors="coerce")
        for index in range(1, len(data)):
            previous_close = close.iloc[index - 1]
            current_reference = reference.iloc[index]
            if pd.isna(previous_close) or pd.isna(current_reference):
                continue
            if previous_close <= 0 or current_reference <= 0:
                continue
            ratio = float(current_reference / previous_close)
            if abs(ratio - 1.0) <= 0.005 or ratio < 0.2 or ratio > 5.0:
                continue
            event_date = int(data.loc[index, "date"])
            if cutoff is not None and event_date > cutoff:
                continue
            official_event_dates = {int(event["date"]) for event in applied_events}
            if any(abs(event_date - source_date) <= 7 for source_date in official_event_dates):
                continue
            for prior_index in range(index):
                factors[prior_index] *= ratio
            inferred_events.append({
                "date": event_date, "ratio": round(ratio, 8),
                "previous_close": round(float(previous_close), 4),
                "reference_price": round(float(current_reference), 4),
                "source": "priceYesterday_inference",
                "status": "inferred_unverified",
            })

    data["adjustment_factor_inferred"] = factors
    for col in PRICE_COLUMNS:
        if col in data.columns:
            data[col] = pd.to_numeric(data[col], errors="coerce") * data["adjustment_factor_inferred"]

    all_events = applied_events + inferred_events
    raw_column_coverage = {}
    for column in PRICE_COLUMNS:
        raw_name = f"raw_{column}"
        if raw_name in data.columns:
            raw_column_coverage[column] = {
                "present": True,
                "valid_records": int(pd.to_numeric(data[raw_name], errors="coerce").gt(0).sum()),
                "total_records": int(len(data)),
            }
        else:
            raw_column_coverage[column] = {
                "present": False, "valid_records": 0, "total_records": int(len(data)),
            }
    missing_raw_columns = [name for name, info in raw_column_coverage.items() if not info["present"]]
    status = (
        "tsetmc_events_plus_reference_fallback_unverified"
        if applied_events and inferred_events else
        "tsetmc_events_applied_source_unverified"
        if applied_events else
        "inferred_adjustments_applied_unverified"
        if inferred_events else
        "no_reference_break_detected_unverified"
    )
    # Cross-check suspicious official-close rows against source-reported or
    # inferred adjustment events. This is correlation evidence only, not proof.
    def numeric_column(name):
        if name in data.columns:
            return pd.to_numeric(data[name], errors="coerce")
        return pd.Series(float("nan"), index=data.index, dtype=float)

    close_values = numeric_column("raw_close")
    last_values = numeric_column("raw_last")
    high_values = numeric_column("raw_high")
    low_values = numeric_column("raw_low")
    volume_values = numeric_column("volume")
    suspicious_close = (
        close_values.notna() & high_values.notna() & low_values.notna()
        & ((close_values < low_values) | (close_values > high_values))
    )
    traded_suspicious = suspicious_close & volume_values.fillna(0).gt(0)
    last_inside = last_values.between(low_values, high_values, inclusive="both")
    suspicious_dates = [
        int(value) for value in raw_dates[traded_suspicious].dropna().tolist()
    ]
    event_dates = [int(event["date"]) for event in all_events]
    matched_suspicious_dates = [
        date for date in suspicious_dates
        if any(abs(date - event_date) <= 7 for event_date in event_dates)
    ]

    return data, {
        "status": status,
        "as_of_date": cutoff,
        "temporal_scope": "history_and_events_truncated_to_as_of_date" if cutoff is not None else "full_supplied_history_and_event_bundle",
        "price_adjustment_events": len(price_dates),
        "share_change_events": sum(event["source"] == "tsetmc_share_change" for event in applied_events),
        "inferred_reference_breaks": len(inferred_events),
        "event_count": len(all_events),
        "raw_price_column_coverage": raw_column_coverage,
        "missing_raw_price_columns": missing_raw_columns,
        "raw_price_audit_status": "complete" if not missing_raw_columns else "partial_missing_source_columns",
        "adjustment_verification_status": "unverified_provider_events_and_or_reference_inference",
        "independent_total_return_series_available": False,
        "raw_close_outside_range_records": int(suspicious_close.sum()),
        "raw_close_outside_range_nonzero_volume_records": int(traded_suspicious.sum()),
        "raw_close_outside_range_last_inside_records": int((traded_suspicious & last_inside).sum()),
        "raw_close_outside_range_event_nearby_7d": len(matched_suspicious_dates),
        "raw_close_outside_range_without_event_nearby_7d": max(0, len(suspicious_dates) - len(matched_suspicious_dates)),
        "event_crosscheck_status": "correlated_unverified" if event_dates and suspicious_dates else "unavailable_or_no_matches",
        "event_crosscheck_note": "A date within seven days of a reported/inferred event is a correlation flag only; it does not verify the adjustment.",
        "events": [
            {**event, "ratio": round(float(event["ratio"]), 8)}
            for event in all_events
        ],
        "method": "TSETMC_price_adjust_list_plus_share_change_with_priceYesterday_fallback",
        "warning": "TSETMC event feeds may be incomplete; source-reported and inferred events require validation against Codal and official notices.",
    }

def _regression_channel(window: pd.DataFrame, years: int, adjustment_status: str) -> dict:
    """Fit a robust parallel log-price regression envelope; never extrapolate."""
    required = {"date", "close"}
    if window.empty or not required.issubset(window.columns):
        return {"status": "insufficient_data", "years": years}
    close = pd.to_numeric(window["close"], errors="coerce")
    valid = close.notna() & close.gt(0)
    data = window.loc[valid].copy()
    close = close.loc[valid].astype(float)
    expected_sessions = max(80, int(years * 252 * 0.65))
    first_dt = pd.to_datetime(str(int(pd.to_numeric(data["date"]).iloc[0])), format="%Y%m%d", errors="coerce")
    last_dt = pd.to_datetime(str(int(pd.to_numeric(data["date"]).iloc[-1])), format="%Y%m%d", errors="coerce")
    coverage_ratio = ((last_dt - first_dt).days / (years * 365.25)) if pd.notna(first_dt) and pd.notna(last_dt) else 0.0
    if len(data) < expected_sessions or coverage_ratio < 0.90:
        return {
            "status": "insufficient_history", "years": years,
            "records": int(len(data)), "minimum_records": expected_sessions,
            "available_years": round(max(0.0, (last_dt - first_dt).days / 365.25), 2) if pd.notna(first_dt) and pd.notna(last_dt) else 0.0,
            "coverage_ratio": round(float(coverage_ratio), 3),
        }

    # Fit log prices to avoid a high nominal price level dominating the channel.
    x = np.arange(len(close), dtype=float)
    y = np.log(close.to_numpy())
    slope, intercept = np.polyfit(x, y, 1)
    fitted = intercept + slope * x
    residual = y - fitted
    lower_offset, upper_offset = np.quantile(residual, [0.10, 0.90])
    lower_log = fitted + lower_offset
    upper_log = fitted + upper_offset
    width = max(float(upper_offset - lower_offset), 1e-9)
    lower_now = float(np.exp(lower_log[-1]))
    upper_now = float(np.exp(upper_log[-1]))
    lower_start = float(np.exp(lower_log[0]))
    upper_start = float(np.exp(upper_log[0]))
    last = float(close.iloc[-1])
    position = (np.log(last) - lower_log[-1]) / width
    ss_total = float(np.sum((y - y.mean()) ** 2))
    ss_residual = float(np.sum((y - fitted) ** 2))
    r_squared = 1.0 - ss_residual / ss_total if ss_total > 0 else None
    annualized_slope = float(np.exp(slope * 252) - 1)
    direction = "ascending" if annualized_slope > 0.05 else "descending" if annualized_slope < -0.05 else "sideways"
    touch_band = max(width * 0.08, 0.002)
    lower_touches = int(np.sum(np.abs(residual - lower_offset) <= touch_band))
    upper_touches = int(np.sum(np.abs(residual - upper_offset) <= touch_band))
    return {
        "status": "calculated",
        "method": "log_price_linear_regression_quantile_envelope",
        "years": years, "records": int(len(data)),
        "first_date": int(pd.to_numeric(data["date"]).iloc[0]),
        "last_date": int(pd.to_numeric(data["date"]).iloc[-1]),
        "direction": direction,
        "annualized_slope_pct": round(annualized_slope * 100, 2),
        "lower_channel_now": round(lower_now, 4),
        "upper_channel_now": round(upper_now, 4),
        "lower_channel_start": round(lower_start, 4),
        "upper_channel_start": round(upper_start, 4),
        "position_pct": round(float(position * 100), 2),
        "lower_boundary_touches": lower_touches,
        "upper_boundary_touches": upper_touches,
        "r_squared": round(float(r_squared), 4) if r_squared is not None else None,
        "adjustment_status": adjustment_status,
        "quality": "low" if r_squared is None or r_squared < 0.25 else "moderate" if r_squared < 0.55 else "higher_fit",
        "warning": "Statistical regression channel, not a manually confirmed pivot channel; corporate-action adjustment is not exchange-certified.",
    }


def analyze_history_horizons(
    history: pd.DataFrame,
    minimum_records: int = 20,
    adjustment_status: str = "not_verified",
) -> dict:
    """Fast multi-horizon diagnostics and long-term regression channels.

    This deliberately avoids recalculating the full indicator/scoring stack for
    every lookback. The core daily score is calculated once by the scanner.
    """
    if history is None or history.empty or "date" not in history.columns or "close" not in history.columns:
        return {"status": "unavailable", "horizons": {}, "channels": {}}

    data = history.copy()
    data["_date_num"] = pd.to_numeric(data["date"], errors="coerce")
    date_text = data["_date_num"].astype("Int64").astype(str)
    data["_parsed_date"] = pd.to_datetime(date_text, format="%Y%m%d", errors="coerce")
    data["close"] = pd.to_numeric(data["close"], errors="coerce")
    data = data.dropna(subset=["_parsed_date", "close"])
    data = data[(data["_date_num"] > 0) & (data["close"] > 0)]
    data = data.drop_duplicates("_date_num", keep="last").sort_values("_parsed_date").reset_index(drop=True)
    if data.empty:
        return {"status": "unavailable", "horizons": {}, "channels": {}}

    latest_date = data["_parsed_date"].iloc[-1]
    latest_close = float(data["close"].iloc[-1])
    horizons = {}
    for label, days in HORIZONS_DAYS.items():
        start_date = latest_date - pd.Timedelta(days=days)
        window = data.loc[data["_parsed_date"] >= start_date]
        count = len(window)
        first_close = float(window["close"].iloc[0]) if count else None
        required_records = 3 if label == "1w" else 10 if label == "1m" else max(minimum_records, int((days / 365.25) * 252 * 0.65))
        coverage_ratio = ((latest_date - window["_parsed_date"].iloc[0]).days / days) if count else 0.0
        minimum_coverage = 0.50 if label == "1w" else 0.75 if label == "1m" else 0.90
        available = count >= required_records and coverage_ratio >= minimum_coverage
        ret = ((latest_close / first_close) - 1) * 100 if available and first_close else None
        trend = "unknown"
        sma20 = sma50 = sma200 = None
        if available:
            series = window["close"].astype(float)
            sma20 = float(series.tail(20).mean()) if count >= 20 else None
            sma50 = float(series.tail(50).mean()) if count >= 50 else None
            sma200 = float(series.tail(200).mean()) if count >= 200 else None
            if sma20 and sma50 and latest_close > sma20 > sma50:
                trend = "bullish"
            elif sma20 and sma50 and latest_close < sma20 < sma50:
                trend = "bearish"
            else:
                trend = "mixed"
        horizons[label] = {
            "calendar_days": days, "records": int(count),
            "first_date": int(window["_date_num"].iloc[0]) if count else None,
            "last_date": int(window["_date_num"].iloc[-1]) if count else None,
            "available": bool(available), "minimum_records": required_records, "coverage_ratio": round(float(coverage_ratio), 3), "return_pct": round(float(ret), 2) if ret is not None else None,
            "trend": trend,
            "sma20": round(sma20, 4) if sma20 is not None else None,
            "sma50": round(sma50, 4) if sma50 is not None else None,
            "sma200": round(sma200, 4) if sma200 is not None else None,
            "score_status": "diagnostic_only_no_repeated_indicator_scoring" if available else "insufficient_records",
        }

    channels = {}
    for years in CHANNEL_HORIZONS_YEARS:
        start_date = latest_date - pd.Timedelta(days=int(years * 365.25))
        window = data.loc[data["_parsed_date"] >= start_date]
        channels[f"{years}y"] = _regression_channel(window, years, adjustment_status)

    oldest = data["_parsed_date"].iloc[0]
    years_available = max(0.0, (latest_date - oldest).days / 365.25)
    return {
        "status": "ok",
        "latest_date": int(data["_date_num"].iloc[-1]),
        "oldest_date": int(data["_date_num"].iloc[0]),
        "calendar_years_available": round(years_available, 2),
        "total_records": int(len(data)),
        "horizons": horizons,
        "channels": channels,
        "calculation_method": "single_pass_window_diagnostics_plus_six_regression_channels",
        "adjustment_status": adjustment_status,
        "note": "Horizon diagnostics are not separate calibrated buy signals. Channels are calculated only when history coverage meets the minimum session threshold.",
    }
