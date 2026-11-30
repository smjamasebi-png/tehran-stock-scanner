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


def apply_inferred_price_adjustments(history: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Back-adjust prior OHLC prices using reference-price breaks, preserving raw fields.

    An event is inferred when today's exchange reference price (priceYesterday)
    differs materially from the previous session's official close. The inferred
    factor is applied only to earlier observations. It is intentionally labelled
    unverified because this heuristic cannot reliably distinguish dividends,
    capital increases, symbol changes, missing sessions or source corrections.
    """
    if history is None or history.empty:
        return pd.DataFrame() if history is None else history.copy(), {
            "status": "unavailable", "events": [], "event_count": 0
        }

    data = history.copy().sort_values("date").reset_index(drop=True)
    for col in PRICE_COLUMNS:
        if col in data.columns:
            data[f"raw_{col}"] = pd.to_numeric(data[col], errors="coerce")

    factors = [1.0] * len(data)
    events = []
    if "price_yesterday" in data.columns and "close" in data.columns:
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
            deviation = abs(ratio - 1.0)
            if deviation <= 0.005:
                continue
            if ratio < 0.2 or ratio > 5.0:
                events.append({
                    "date": int(data.loc[index, "date"]),
                    "ratio": round(ratio, 8),
                    "status": "rejected_implausible_factor",
                })
                continue
            for prior_index in range(index):
                factors[prior_index] *= ratio
            events.append({
                "date": int(data.loc[index, "date"]),
                "ratio": round(ratio, 8),
                "previous_close": round(float(previous_close), 4),
                "reference_price": round(float(current_reference), 4),
                "status": "inferred_unverified",
            })

    data["adjustment_factor_inferred"] = factors
    for col in PRICE_COLUMNS:
        if col in data.columns:
            data[col] = pd.to_numeric(data[col], errors="coerce") * data["adjustment_factor_inferred"]

    status = (
        "inferred_adjustments_applied_unverified"
        if any(event["status"] == "inferred_unverified" for event in events)
        else "no_reference_break_detected_unverified"
    )
    return data, {
        "status": status,
        "method": "priceYesterday_vs_previous_raw_pClosing_breaks",
        "threshold_pct": 0.5,
        "events": events,
        "event_count": sum(event["status"] == "inferred_unverified" for event in events),
        "warning": "Heuristic only; confirm against official corporate-action notices and a verified adjusted-price source.",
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
