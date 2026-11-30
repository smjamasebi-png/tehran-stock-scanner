"""Compare TSETMC trade-history endpoint modes on the same bounded sample.

This is diagnostic only: it does not change production scoring or trade-volume logic.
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
MODES = ["false", "true"]
OUTPUT = Path("tsetmc_mode_comparison.json")


def raw_counts(rows, key):
    return dict(Counter(json.dumps(
        row.get(key, "<MISSING>"), ensure_ascii=False, sort_keys=True
    ) for row in rows if isinstance(row, dict)))


def main():
    started = time.monotonic()
    report = {
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "symbols": SYMBOLS,
        "sessions_per_symbol": SESSIONS_PER_SYMBOL,
        "modes": MODES,
        "results": [],
        "summary": {"requests_attempted": 0, "request_errors": 0},
    }
    market = get_market_watch()
    for symbol in SYMBOLS:
        matches = market[market["symbol"].astype(str).str.strip() == symbol]
        if matches.empty:
            report["results"].append({"symbol": symbol, "status": "SYMBOL_NOT_IN_MARKET_WATCH"})
            continue
        ins_code = str(matches.iloc[0]["ins_code"])
        history = get_daily_history(ins_code, pause=0)
        if history.empty:
            report["results"].append({"symbol": symbol, "status": "NO_DAILY_HISTORY"})
            continue
        for _, daily in history.tail(SESSIONS_PER_SYMBOL).iloc[::-1].iterrows():
            date = str(int(daily["date"]))
            for mode in MODES:
                item = {
                    "symbol": symbol, "ins_code": ins_code, "date": date,
                    "daily_volume": float(daily["volume"]), "mode": mode,
                }
                report["summary"]["requests_attempted"] += 1
                try:
                    rows = get_trade_history(ins_code, date, mode=mode)
                    rec = reconcile_trade_history(rows, daily_volume=float(daily["volume"]))
                    item.update({
                        "status": "OK",
                        "raw_rows": len(rows),
                        "row_fields": sorted({k for r in rows if isinstance(r, dict) for k in r}),
                        "canceled_raw_value_counts": raw_counts(rows, "canceled"),
                        "sample_rows": rows[:3],
                        "reconciliation": {
                            k: rec.get(k) for k in (
                                "raw_row_count", "unique_row_count", "exact_duplicate_rows",
                                "status_row_counts", "valid_volume", "canceled_volume",
                                "unknown_volume", "missing_volume_rows", "status_complete",
                                "valid_volume_matches_daily", "valid_volume_minus_daily",
                            )
                        },
                    })
                except Exception as exc:
                    item.update({"status": "REQUEST_ERROR", "error": repr(exc)})
                    report["summary"]["request_errors"] += 1
                report["results"].append(item)
                print(json.dumps(item, ensure_ascii=False, default=str), flush=True)
                OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                time.sleep(0.25)
    report["elapsed_seconds"] = round(time.monotonic() - started, 2)
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("===== MODE COMPARISON SUMMARY =====", flush=True)
    print(json.dumps(report["summary"], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
