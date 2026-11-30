"""Bounded, resumable-in-practice TSETMC live audit for a small symbol/date sample.

This diagnostic intentionally performs at most six trade-history requests per run:
three explicitly selected liquid symbols and their two latest available sessions.
Each request uses the existing bounded timeout/retry policy in data.market_data.
"""
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from data.market_data import get_market_watch, get_daily_history, get_trade_history
from data.trade_history import reconcile_trade_history

SYMBOLS = ["خودرو", "شستا", "ذوب"]
SESSIONS_PER_SYMBOL = 2
OUTPUT = Path("tsetmc_live_audit.json")


def main():
    started = time.monotonic()
    report = {
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "symbols_requested": SYMBOLS,
        "sessions_per_symbol": SESSIONS_PER_SYMBOL,
        "results": [],
        "summary": {
            "requests_attempted": 0,
            "verified_matches": 0,
            "mismatches": 0,
            "incomplete_status": 0,
            "request_errors": 0,
        },
    }

    print("===== BOUNDED TSETMC LIVE AUDIT =====", flush=True)
    print(f"Symbols: {', '.join(SYMBOLS)} | sessions per symbol: {SESSIONS_PER_SYMBOL}", flush=True)

    market = get_market_watch()
    for symbol in SYMBOLS:
        matches = market[market["symbol"].astype(str).str.strip() == symbol]
        if matches.empty:
            item = {"symbol": symbol, "status": "SYMBOL_NOT_IN_MARKET_WATCH"}
            report["results"].append(item)
            print(json.dumps(item, ensure_ascii=False), flush=True)
            continue

        ins_code = str(matches.iloc[0]["ins_code"])
        print(f"[{symbol}] loading daily history for instrument {ins_code}", flush=True)
        history = get_daily_history(ins_code, pause=0)
        if history.empty:
            item = {"symbol": symbol, "ins_code": ins_code, "status": "NO_DAILY_HISTORY"}
            report["results"].append(item)
            print(json.dumps(item, ensure_ascii=False), flush=True)
            continue

        sessions = history.tail(SESSIONS_PER_SYMBOL).iloc[::-1]
        for _, daily in sessions.iterrows():
            date_value = daily["date"]
            if date_value is None:
                continue
            audit_date = str(int(date_value))
            daily_volume = float(daily["volume"])
            result = {
                "symbol": symbol,
                "ins_code": ins_code,
                "date": audit_date,
                "daily_volume": daily_volume,
                "status": "REQUESTING",
            }
            report["summary"]["requests_attempted"] += 1
            print(f"[{symbol} {audit_date}] requesting trade details...", flush=True)
            try:
                rows = get_trade_history(ins_code, audit_date, mode="false")
                reconciliation = reconcile_trade_history(rows, daily_volume=daily_volume)
                canceled_values = Counter(
                    json.dumps(row.get("canceled", "<MISSING>"), ensure_ascii=False, sort_keys=True)
                    for row in rows if isinstance(row, dict)
                )
                result.update({
                    "trade_row_fields": sorted({key for row in rows if isinstance(row, dict) for key in row}),
                    "canceled_raw_value_counts": dict(canceled_values),
                    "sample_trade_rows": rows[:2],
                    "status": "OK",
                    "raw_rows": reconciliation["raw_row_count"],
                    "unique_rows": reconciliation["unique_row_count"],
                    "exact_duplicate_rows": reconciliation["exact_duplicate_rows"],
                    "status_row_counts": reconciliation["status_row_counts"],
                    "valid_volume": reconciliation["valid_volume"],
                    "canceled_volume": reconciliation["canceled_volume"],
                    "unknown_volume": reconciliation["unknown_volume"],
                    "missing_volume_rows": reconciliation["missing_volume_rows"],
                    "status_complete": reconciliation["status_complete"],
                    "valid_volume_matches_daily": reconciliation["valid_volume_matches_daily"],
                    "valid_volume_minus_daily": reconciliation["valid_volume_minus_daily"],
                })
                if not reconciliation["status_complete"]:
                    report["summary"]["incomplete_status"] += 1
                elif reconciliation["valid_volume_matches_daily"]:
                    report["summary"]["verified_matches"] += 1
                else:
                    report["summary"]["mismatches"] += 1
            except Exception as exc:
                result.update({"status": "REQUEST_ERROR", "error": repr(exc)})
                report["summary"]["request_errors"] += 1

            report["results"].append(result)
            print(json.dumps(result, ensure_ascii=False, default=str), flush=True)
            OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            time.sleep(0.2)

    report["elapsed_seconds"] = round(time.monotonic() - started, 2)
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("===== AUDIT SUMMARY =====", flush=True)
    print(json.dumps(report["summary"], ensure_ascii=False), flush=True)
    print(f"Elapsed seconds: {report['elapsed_seconds']}", flush=True)
    print(f"Saved report: {OUTPUT}", flush=True)


if __name__ == "__main__":
    main()
