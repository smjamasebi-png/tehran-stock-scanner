"""Multi-symbol Tehran market technical screener.

Signals are calculated only from validated daily history (close-based).
This is a screening aid, not an automatic order or investment recommendation.
"""
from __future__ import annotations

import time
import pandas as pd

from data.market_data import get_market_watch, get_daily_history, get_trade_history
from data.data_quality import check_history, prepare_history
from data.indicators import calculate_indicators
from data.scoring import add_volume_average, score_latest_signal
from data.trade_history import reconcile_trade_history


MIN_HISTORY = 60
REQUEST_PAUSE = 0.2
TOP_N = 20


def prepare_valid_history(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Audit, deduplicate, and retain usable daily OHLCV rows.

    Duplicate dates are reconciled with the existing keep-last policy.
    Rows with missing/non-positive OHLCV or inconsistent ranges are excluded.
    A zero-volume session is not used as a price/volume signal.
    """
    audit = check_history(raw)
    history = prepare_history(raw)
    if history.empty:
        return history, audit

    numeric = ["close", "last", "high", "low", "volume"]
    for column in numeric:
        history[column] = pd.to_numeric(history[column], errors="coerce")

    valid = (
        history["date"].notna()
        & (history["date"] > 0)
        & history[numeric].notna().all(axis=1)
        & (history[numeric] > 0).all(axis=1)
        & (history["high"] >= history["low"])
        & (history["close"] >= history["low"])
        & (history["close"] <= history["high"])
        & (history["last"] >= history["low"])
        & (history["last"] <= history["high"])
    )
    cleaned = history.loc[valid].copy().reset_index(drop=True)
    audit["usable_records"] = len(cleaned)
    audit["excluded_records_after_validation"] = len(history) - len(cleaned)
    return cleaned, audit


def analyze_symbol(symbol_row: pd.Series) -> dict:
    """Fetch and score one symbol. Errors are returned as structured results."""
    symbol = str(symbol_row.get("symbol", "")).strip()
    ins_code = str(symbol_row.get("ins_code", "")).strip()
    result = {
        "symbol": symbol or ins_code,
        "ins_code": ins_code,
        "score": None,
        "rating": "error",
        "date": None,
        "close": None,
        "points": None,
        "available_points": None,
        "reasons": [],
        "error": None,
        "_indicators": None,
        "volume_audit_status": "not_checked",
        "volume_audit": None,
        "volume_rule_included": None,
        "block_trade_status": "not_assessed",
    }
    try:
        raw = get_daily_history(ins_code, pause=0, preserve_invalid=True)
        history, audit = prepare_valid_history(raw)
        result["history_records"] = len(history)
        result["audit"] = audit

        if len(history) < MIN_HISTORY:
            result["rating"] = "insufficient_history"
            result["error"] = (
                f"Only {len(history)} usable daily records; "
                f"{MIN_HISTORY} required."
            )
            return result

        indicators = calculate_indicators(history)
        indicators = add_volume_average(indicators)
        result["_indicators"] = indicators
        signal = score_latest_signal(indicators)

        latest = indicators.iloc[-1]
        result.update({
            "date": int(latest["date"]),
            "close": float(latest["close"]),
            "score": signal["score"],
            "rating": signal["rating"],
            "points": signal["points"],
            "available_points": signal["available_points"],
            "reasons": signal["reasons"],
            "unavailable": signal["unavailable"],
        })
        if not signal["ready"]:
            result["error"] = "Insufficient indicator coverage for a reliable score."
        return result
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result


def validate_trade_volume(result: dict) -> dict:
    """Audit the latest scored session against explicit, non-canceled trade rows.

    Only shortlisted symbols reach this function. If trade-detail status is
    incomplete or valid trade volume does not reconcile to daily OHLCV volume,
    the volume-expansion rule is removed from the score rather than trusted.
    Block-trade instrument relationships are deliberately not inferred here.
    """
    indicators = result.get("_indicators")
    if indicators is None or indicators.empty:
        result["volume_audit_status"] = "unavailable"
        result["volume_rule_included"] = False
        return result

    latest = indicators.iloc[-1]
    date = int(latest["date"])
    daily_volume = float(latest["volume"])
    try:
        rows = get_trade_history(result["ins_code"], date, mode="false")
        audit = reconcile_trade_history(rows, daily_volume=daily_volume)
        trusted = (
            audit["status_complete"]
            and audit["valid_volume_matches_daily"]
        )
        result["volume_audit"] = {
            "date": date,
            "raw_rows": audit["raw_row_count"],
            "unique_rows": audit["unique_row_count"],
            "valid_rows": audit["status_row_counts"]["valid"],
            "canceled_rows": audit["status_row_counts"]["canceled"],
            "unknown_rows": audit["status_row_counts"]["unknown"],
            "daily_volume": audit["daily_volume"],
            "valid_volume": audit["valid_volume"],
            "canceled_volume": audit["canceled_volume"],
            "unknown_volume": audit["unknown_volume"],
            "status_complete": audit["status_complete"],
            "valid_volume_matches_daily": audit["valid_volume_matches_daily"],
        }
        result["volume_audit_status"] = "verified" if trusted else "unverified"
    except Exception as exc:
        trusted = False
        result["volume_audit_status"] = "unavailable"
        result["volume_audit"] = {
            "date": date,
            "error": f"{type(exc).__name__}: {exc}",
        }

    result["volume_rule_included"] = bool(trusted)
    if not trusted:
        signal = score_latest_signal(
            indicators, excluded_rules={"volume_expansion"}
        )
        result.update({
            "score": signal["score"],
            "rating": signal["rating"],
            "points": signal["points"],
            "available_points": signal["available_points"],
            "reasons": signal["reasons"],
            "unavailable": signal["unavailable"],
        })
        if not signal["ready"]:
            result["error"] = "Insufficient indicator coverage after volume audit."
    return result


def main():
    print("TEHRAN STOCK MARKET — TECHNICAL SCREENER")
    print("Signals use the latest validated daily close; no intraday last price.")
    market = get_market_watch()
    print(f"Market-watch instruments received: {len(market)}")

    results = []
    total = len(market)
    for index, (_, row) in enumerate(market.iterrows(), start=1):
        item = analyze_symbol(row)
        results.append(item)
        if index % 25 == 0 or index == total:
            print(f"Progress: {index}/{total}")
        if REQUEST_PAUSE:
            time.sleep(REQUEST_PAUSE)

    frame = pd.DataFrame(results)
    if frame.empty:
        print("No symbols could be analyzed.")
        return

    initial_scored = frame[frame["score"].notna()].sort_values(
        ["score", "available_points"], ascending=[False, False]
    )
    shortlist_indices = initial_scored.head(TOP_N).index.tolist()
    print(f"Trade-detail volume audit for initial top {len(shortlist_indices)} candidates...")
    for index in shortlist_indices:
        validate_trade_volume(results[index])

    # The final ranking contains only symbols whose volume audit was attempted.
    # Unselected symbols are not allowed to outrank audited symbols on unverified volume.
    for item in results:
        item.pop("_indicators", None)
    frame = pd.DataFrame(results)
    scored = frame[
        frame["score"].notna()
        & frame["volume_audit_status"].isin(["verified", "unverified", "unavailable"])
    ].sort_values(["score", "available_points"], ascending=[False, False])

    print("\nTOP TECHNICAL CANDIDATES (SHORTLIST VOLUME-AUDITED)")
    if scored.empty:
        print("No shortlisted symbols had sufficient data for a volume-audited score.")
    else:
        display = scored.head(TOP_N)
        print(display[[
            "symbol", "date", "close", "score", "rating",
            "points", "available_points", "volume_audit_status",
            "volume_rule_included"
        ]].to_string(index=False))
        print("\nSIGNAL REASONS")
        for _, item in display.iterrows():
            print(f"{item['symbol']} ({item['score']}/100): " +
                  "، ".join(item["reasons"]))

    print("\nSCAN SUMMARY")
    print("Market instruments:", len(frame))
    print("Scored symbols:", len(scored))
    print("Insufficient history:", int((frame["rating"] == "insufficient_history").sum()))
    print("Volume-audited shortlist:", int(frame["volume_audit_status"].isin(["verified", "unverified", "unavailable"]).sum()))
    print("Volume verified:", int((frame["volume_audit_status"] == "verified").sum()))
    print("Volume unverified/unavailable:", int(frame["volume_audit_status"].isin(["unverified", "unavailable"]).sum()))
    print("Errors:", int(frame["error"].notna().sum()))
    print("\nNote: market-watch can include funds, rights, and other instruments.")
    print("Instrument-type filtering requires verified TSETMC instrument metadata.")
    print("Block-trade related instruments are not inferred or added to volume; they require separate identity/segment validation.")
    print("This ranking is a technical screen, not a buy order or guarantee.")


if __name__ == "__main__":
    main()
