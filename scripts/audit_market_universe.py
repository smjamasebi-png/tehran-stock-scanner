"""Bounded audit of TSETMC common-stock market coverage.

This audit intentionally makes at most five sequential MarketWatch requests.
It does not probe unrelated fund/search APIs and never auto-imports symbols.
"""
from __future__ import annotations

import csv
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE = "https://cdn.tsetmc.com/api"
MARKET_CODES = (0, 1, 2, 4, 18)
PARAMS = {
    "industrialGroup": "",
    "showTraded": "false",
    "withBestLimits": "false",
    "hEven": "0",
    "RefID": "0",
}
for index in range(9):
    PARAMS[f"paperTypes[{index}]"] = str(index + 1)

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
    "Accept-Encoding": "identity",
}
TIMEOUT = (8, 20)
MAX_ATTEMPTS = 3


def get_market_snapshot(session: requests.Session, market_code: int) -> dict:
    params = dict(PARAMS, market=str(market_code))
    url = f"{BASE}/ClosingPrice/GetMarketWatch"
    last_error = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            response = session.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
            if response.status_code in (429, 500, 502, 503, 504):
                response.raise_for_status()
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("marketwatch"), list):
                raise ValueError(f"Unexpected MarketWatch payload for market={market_code}")
            return payload
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt + 1 >= MAX_ATTEMPTS:
                break
            time.sleep(0.8 * (2 ** attempt))
    raise RuntimeError(f"MarketWatch failed for market={market_code}: {last_error}")


def main() -> None:
    all_instruments: dict[str, dict] = {}
    all_common_stocks: dict[str, dict] = {}
    market_summaries: dict[str, dict] = {}
    request_errors: list[dict] = []

    with requests.Session() as session:
        for market_code in MARKET_CODES:
            try:
                payload = get_market_snapshot(session, market_code)
                rows = payload["marketwatch"]
            except Exception as exc:
                request_errors.append({
                    "market_code": market_code,
                    "error": f"{type(exc).__name__}: {exc}",
                })
                market_summaries[str(market_code)] = {
                    "status": "unavailable",
                    "error": request_errors[-1]["error"],
                }
                continue

            unique_market: dict[str, dict] = {}
            for row in rows:
                if not isinstance(row, dict):
                    continue
                code = str(row.get("insCode", "")).strip()
                if not code:
                    continue
                normalized = dict(row)
                normalized["_audit_market_parameter"] = market_code
                all_instruments.setdefault(code, normalized)
                if str(row.get("yVal", row.get("yval", ""))).strip() == "300":
                    unique_market[code] = normalized
                    all_common_stocks.setdefault(code, normalized)

            market_summaries[str(market_code)] = {
                "status": "available",
                "raw_rows": len(rows),
                "unique_instruments": len({
                    str(row.get("insCode", "")).strip()
                    for row in rows
                    if isinstance(row, dict) and str(row.get("insCode", "")).strip()
                }),
                "common_stock_yval_300_unique_inscodes": len(unique_market),
                "common_stock_flow_counts": dict(sorted(Counter(
                    str(row.get("flowTitle") or row.get("flow") or "MISSING")
                    for row in unique_market.values()
                ).items())),
                "common_stock_board_counts": dict(sorted(Counter(
                    str(row.get("cgrValCotTitle") or row.get("cgrValCot") or "MISSING")
                    for row in unique_market.values()
                ).items())),
                "suffix_3_common_stock_candidates": sum(
                    str(row.get("lva", "")).strip().endswith(("3", "۳", "٣"))
                    for row in unique_market.values()
                ),
            }

    common_rows = list(all_common_stocks.values())
    suffix3_rows = [
        row for row in common_rows
        if str(row.get("lva", "")).strip().endswith(("3", "۳", "٣"))
    ]
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": f"{BASE}/ClosingPrice/GetMarketWatch",
        "requested_market_codes": list(MARKET_CODES),
        "request_budget": {
            "maximum_marketwatch_calls": len(MARKET_CODES) * MAX_ATTEMPTS,
            "market_codes_requested": len(MARKET_CODES),
            "max_attempts_per_market": MAX_ATTEMPTS,
            "sequential_requests": True,
        },
        "successful_market_parameters": sum(
            item.get("status") == "available" for item in market_summaries.values()
        ),
        "failed_market_parameters": request_errors,
        "union_all_instruments_unique_inscodes": len(all_instruments),
        "union_common_stock_yval_300_unique_inscodes": len(common_rows),
        "union_flow_title_counts": dict(sorted(Counter(
            str(row.get("flowTitle") or row.get("flow") or "MISSING")
            for row in common_rows
        ).items())),
        "union_board_title_counts": dict(sorted(Counter(
            str(row.get("cgrValCotTitle") or row.get("cgrValCot") or "MISSING")
            for row in common_rows
        ).items())),
        "suffix_3_common_stock_candidates_retained": len(suffix3_rows),
        "suffix_3_examples": [str(row.get("lva", "")) for row in suffix3_rows[:60]],
        "coverage_interpretation": (
            "Counts are unique insCode observations for the requested MarketWatch "
            "market parameters. They are an audit baseline, not proof that every "
            "exchange board or every common share is included."
        ),
    }

    output = Path("reports/universe_audit")
    output.mkdir(parents=True, exist_ok=True)
    (output / "universe_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    def write_rows(filename: str, rows: list[dict]) -> None:
        if not rows:
            return
        fields = sorted({key for row in rows for key in row})
        with (output / filename).open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    write_rows("all_marketwatch_instruments.csv", list(all_instruments.values()))
    write_rows("common_stocks_yval300.csv", common_rows)
    write_rows("suffix3_common_stock_candidates.csv", suffix3_rows)

    print("UNIVERSE_AUDIT_SUMMARY=" + json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
