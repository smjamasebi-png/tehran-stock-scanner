"""Multi-horizon history diagnostics and conservative corporate-action adjustment.

TSETMC's priceYesterday is used to infer reference-price discontinuities.
This is a diagnostic adjustment, not an exchange-certified adjusted-price feed.
"""
from __future__ import annotations

import pandas as pd

from data.indicators import calculate_indicators
from data.scoring import add_volume_average, score_latest_signal


HORIZONS_DAYS = {
    "3m": 92,
    "6m": 183,
    "1y": 365,
    "3y": 1095,
    "5y": 1825,
}
PRICE_COLUMNS = ("open", "high", "low", "last", "close")


def apply_inferred_price_adjustments(
    history: pd.DataFrame,
    corporate_events: dict | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Apply TSETMC event ratios plus a clearly labelled reference-price fallback.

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
    close_values = pd.to_numeric(data.get("raw_close"), errors="coerce")
    last_values = pd.to_numeric(data.get("raw_last"), errors="coerce")
    high_values = pd.to_numeric(data.get("raw_high"), errors="coerce")
    low_values = pd.to_numeric(data.get("raw_low"), errors="coerce")
    volume_values = pd.to_numeric(data.get("volume"), errors="coerce")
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
        "price_adjustment_events": len(price_dates),
        "share_change_events": sum(event["source"] == "tsetmc_share_change" for event in applied_events),
        "inferred_reference_breaks": len(inferred_events),
        "event_count": len(all_events),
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

def analyze_history_horizons(history: pd.DataFrame, minimum_records: int = 40) -> dict:
    """Report actual coverage and independently calculate technical scores by horizon."""
    if history is None or history.empty or "date" not in history.columns:
        return {"status": "unavailable", "horizons": {}}

    data = history.copy()
    date_text = pd.to_numeric(data["date"], errors="coerce").astype("Int64").astype(str)
    data["_parsed_date"] = pd.to_datetime(date_text, format="%Y%m%d", errors="coerce")
    data = data.dropna(subset=["_parsed_date"]).sort_values("_parsed_date")
    if data.empty:
        return {"status": "unavailable", "horizons": {}}

    latest_date = data["_parsed_date"].max()
    results = {}
    for label, days in HORIZONS_DAYS.items():
        start_date = latest_date - pd.Timedelta(days=days)
        window = data.loc[data["_parsed_date"] >= start_date].drop(columns=["_parsed_date"]).copy()
        count = len(window)
        record = {
            "calendar_days": days,
            "records": count,
            "first_date": int(window["date"].iloc[0]) if count else None,
            "last_date": int(window["date"].iloc[-1]) if count else None,
            "available": count >= minimum_records,
            "technical_score": None,
            "rating": "insufficient_history",
            "evidence_coverage": None,
        }
        if count >= minimum_records:
            try:
                indicators = add_volume_average(calculate_indicators(window))
                signal = score_latest_signal(indicators)
                record.update({
                    "technical_score": signal.get("score"),
                    "rating": signal.get("rating"),
                    "evidence_coverage": signal.get("available_points"),
                    "score_status": "calculated",
                })
            except Exception as exc:
                record["score_status"] = f"calculation_error:{type(exc).__name__}"
        else:
            record["score_status"] = "insufficient_records"
        results[label] = record

    oldest = data["_parsed_date"].min()
    years = max(0.0, (latest_date - oldest).days / 365.25)
    return {
        "status": "ok",
        "latest_date": int(data["date"].iloc[-1]),
        "oldest_date": int(data["date"].iloc[0]),
        "calendar_years_available": round(years, 2),
        "total_records": int(len(data)),
        "horizons": results,
        "note": "Horizon scores are independent diagnostics; they are not yet additional weighted composite pillars.",
    }
