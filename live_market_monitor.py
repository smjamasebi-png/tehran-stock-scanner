"""Lightweight polling monitor for the latest technical shortlist.

This process polls the bulk TSETMC Market Watch endpoint. It never submits orders
and never changes the daily technical score or its historical indicator inputs.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from data.market_data import get_market_watch
from scanner import attach_live_market_quote


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_candidates(summary_path: Path, limit: int) -> list[dict]:
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    candidates = payload.get("candidates", [])
    unique: list[dict] = []
    seen: set[str] = set()
    for item in candidates:
        code = str(item.get("ins_code", "")).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        unique.append(item)
        if len(unique) >= limit:
            break
    if not unique:
        raise RuntimeError(
            f"No candidates with ins_code found in {summary_path}. "
            "Run the full scanner first and ensure its report is available."
        )
    return unique


def poll_once(candidates: list[dict], snapshot_path: Path, events_path: Path) -> dict:
    received_at = utc_now()
    market = get_market_watch(instrument_types=(300,))
    quote_index = {
        str(row.get("ins_code", "")).strip(): row.to_dict()
        for _, row in market.iterrows()
    }
    observed = []
    for candidate in candidates:
        item = dict(candidate)
        attach_live_market_quote(
            item,
            quote_index.get(str(item.get("ins_code", "")).strip()),
            received_at,
        )
        observed.append({
            "symbol": item.get("symbol"),
            "ins_code": item.get("ins_code"),
            "technical_date": item.get("date"),
            "technical_reference_close": item.get("close"),
            "technical_score": item.get("score"),
            "live_quote": item.get("live_quote"),
            "live_execution_status": item.get("live_execution_status"),
            "trade_plan": item.get("trade_plan"),
        })

    payload = {
        "snapshot_received_at_utc": received_at,
        "source": "TSETMC_ClosingPrice_GetMarketWatch",
        "universe": "common_stocks_yVal_300",
        "candidate_count": len(observed),
        "market_session_status": "not_inferred_from_quote_feed",
        "automatic_orders_submitted": False,
        "candidates": observed,
    }
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = snapshot_path.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    temporary.replace(snapshot_path)
    with events_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    counts: dict[str, int] = {}
    for item in observed:
        status = str(item.get("live_execution_status", "unavailable"))
        counts[status] = counts.get(status, 0) + 1
        quote = item.get("live_quote") or {}
        print(
            "LIVE_QUOTE:",
            json.dumps({
                "symbol": item.get("symbol"),
                "last": quote.get("last_trade_price"),
                "official_close": quote.get("official_closing_price"),
                "trade_count": quote.get("trade_count"),
                "quote_freshness": quote.get("freshness"),
                "quote_status": quote.get("status"),
                "execution_status": status,
            }, ensure_ascii=False),
            flush=True,
        )
    print("LIVE_STATUS_COUNTS:", json.dumps(counts, ensure_ascii=False), flush=True)
    print("LIVE_SNAPSHOT_SAVED:", snapshot_path, flush=True)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--interval-seconds", type=int, default=int(os.getenv("LIVE_POLL_SECONDS", "60")))
    parser.add_argument("--duration-minutes", type=int, default=int(os.getenv("LIVE_DURATION_MINUTES", "300")))
    parser.add_argument("--max-symbols", type=int, default=int(os.getenv("LIVE_MAX_SYMBOLS", "20")))
    parser.add_argument("--reports-dir", type=Path, default=Path(os.getenv("REPORT_DIR", "reports")))
    args = parser.parse_args()
    if args.interval_seconds < 15:
        raise ValueError("Polling interval must be at least 15 seconds to protect the TSETMC source.")
    if not 1 <= args.duration_minutes <= 320:
        raise ValueError("Duration must be between 1 and 320 minutes.")
    if not 1 <= args.max_symbols <= 50:
        raise ValueError("Maximum monitored symbols must be between 1 and 50.")

    summary_path = args.reports_dir / "scan_summary.json"
    candidates = load_candidates(summary_path, args.max_symbols)
    snapshot_path = args.reports_dir / "live_market_snapshot.json"
    events_path = args.reports_dir / "live_market_events.jsonl"
    deadline = time.monotonic() + args.duration_minutes * 60
    print(
        f"LIVE_MONITOR_START: candidates={len(candidates)} "
        f"interval={args.interval_seconds}s duration={args.duration_minutes}m",
        flush=True,
    )
    iteration = 0
    while time.monotonic() < deadline:
        iteration += 1
        started = time.monotonic()
        try:
            poll_once(candidates, snapshot_path, events_path)
        except Exception as exc:
            error = {
                "timestamp_utc": utc_now(),
                "status": "poll_failed",
                "error": f"{type(exc).__name__}: {exc}",
                "automatic_orders_submitted": False,
            }
            print("LIVE_POLL_ERROR:", json.dumps(error, ensure_ascii=False), flush=True)
            with events_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(error, ensure_ascii=False) + "\n")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        elapsed = time.monotonic() - started
        time.sleep(max(0.0, min(args.interval_seconds - elapsed, remaining)))
    print(f"LIVE_MONITOR_COMPLETE: polls={iteration}", flush=True)


if __name__ == "__main__":
    main()
