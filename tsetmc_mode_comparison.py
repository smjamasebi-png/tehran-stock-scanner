"""Compare TSETMC trade-history modes on a bounded live sample.

This is diagnostic only: it does not change the production scanner or infer
that a zero canceled flag proves that no later session-level cancellation exists.
"""
import json
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from data.market_data import get_market_watch, get_daily_history, get_trade_history
from data.trade_history import classify_canceled, reconcile_trade_history

SYMBOLS = ["خودرو", "شستا", "ذوب"]
OUTPUT = Path("tsetmc_mode_comparison.json")


def summarize(rows, daily_volume):
    audit = reconcile_trade_history(rows, daily_volume=daily_volume)
    canceled_values = Counter()
    ntran_groups = defaultdict(list)
    for row in rows:
        if not isinstance(row, dict):
            continue
        canceled_values[str(row.get("canceled", "<MISSING>"))] += 1
        ntran = row.get("nTran")
        if ntran is not None:
            ntran_groups[str(ntran)].append(row)

    repeated_ntran = {
        key: len(items) for key, items in ntran_groups.items() if len(items) > 1
    }
    conflicting_ntran = {
        key: len({json.dumps(item, sort_keys=True, ensure_ascii=False, default=str) for item in items})
        for key, items in ntran_groups.items()
        if len({json.dumps(item, sort_keys=True, ensure_ascii=False, default=str) for item in items}) > 1
    }
    return {
        "raw_rows": audit["raw_row_count"],
        "unique_exact_rows": audit["unique_row_count"],
        "exact_duplicates": audit["exact_duplicate_rows"],
        "status_counts": audit["status_row_counts"],
        "canceled_raw_value_counts": dict(canceled_values),
        "valid_volume": audit["valid_volume"],
        "canceled_volume": audit["canceled_volume"],
        "unknown_volume": audit["unknown_volume"],
        "missing_volume_rows": audit["missing_volume_rows"],
        "status_complete": audit["status_complete"],
        "valid_volume_matches_daily": audit["valid_volume_matches_daily"],
        "valid_volume_minus_daily": audit["valid_volume_minus_daily"],
        "repeated_nTran_keys": len(repeated_ntran),
        "nTran_keys_with_different_rows": len(conflicting_ntran),
        "sample_conflicting_nTran": dict(list(conflicting_ntran.items())[:5]),
    }


def main():
    started = time.monotonic()
    report = {
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "symbols": SYMBOLS,
        "mode_comparison": [],
        "warning": "canceled flag is only row-level evidence; this test cannot prove completeness of later session-level cancellation notices or identify block trades without an independently validated field.",
    }
    print("===== TSETMC TRUE/FALSE MODE COMPARISON =====", flush=True)
    market = get_market_watch()

    for symbol in SYMBOLS:
        matches = market[market["symbol"].astype(str).str.strip() == symbol]
        if matches.empty:
            item = {"symbol": symbol, "status": "SYMBOL_NOT_IN_MARKET_WATCH"}
            report["mode_comparison"].append(item)
            print(json.dumps(item, ensure_ascii=False), flush=True)
            continue

        ins_code = str(matches.iloc[0]["ins_code"])
        history = get_daily_history(ins_code, pause=0)
        if history.empty:
            item = {"symbol": symbol, "status": "NO_DAILY_HISTORY"}
            report["mode_comparison"].append(item)
            print(json.dumps(item, ensure_ascii=False), flush=True)
            continue

        daily = history.iloc[-1]
        date_text = str(int(daily["date"]))
        daily_volume = float(daily["volume"])
        item = {
            "symbol": symbol,
            "ins_code": ins_code,
            "date": date_text,
            "daily_reference_volume": daily_volume,
            "modes": {},
            "status": "OK",
        }
        for mode in ("false", "true"):
            print(f"[{symbol} {date_text}] requesting mode={mode}", flush=True)
            try:
                rows = get_trade_history(ins_code, date_text, mode=mode)
                item["modes"][mode] = summarize(rows, daily_volume)
            except Exception as exc:
                item["modes"][mode] = {"error": repr(exc)}
                item["status"] = "PARTIAL_ERROR"
            time.sleep(0.3)

        false_data = item["modes"].get("false", {})
        true_data = item["modes"].get("true", {})
        item["comparison"] = {
            "row_count_ratio_true_to_false": (
                true_data.get("raw_rows", 0) / false_data["raw_rows"]
                if false_data.get("raw_rows") else None
            ),
            "valid_volume_difference_true_minus_false": (
                true_data["valid_volume"] - false_data["valid_volume"]
                if isinstance(true_data.get("valid_volume"), (int, float))
                and isinstance(false_data.get("valid_volume"), (int, float))
                else None
            ),
            "same_valid_volume": (
                true_data.get("valid_volume") == false_data.get("valid_volume")
                if "valid_volume" in true_data and "valid_volume" in false_data
                else None
            ),
        }
        report["mode_comparison"].append(item)
        print(json.dumps(item, ensure_ascii=False), flush=True)
        OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    report["elapsed_seconds"] = round(time.monotonic() - started, 2)
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("===== COMPARISON COMPLETE =====", flush=True)
    print(f"Elapsed seconds: {report['elapsed_seconds']}", flush=True)
    print(f"Saved report: {OUTPUT}", flush=True)


if __name__ == "__main__":
    main()
