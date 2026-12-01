"""Audit TSETMC's live common-stock universe by market metadata."""
from __future__ import annotations

import csv
import json
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE = "https://cdn.tsetmc.com/api"
PARAMS = {"market": "0", "industrialGroup": "", "showTraded": "false",
          "withBestLimits": "false", "hEven": "0", "RefID": "0"}
for i in range(9):
    PARAMS[f"paperTypes[{i}]"] = str(i + 1)
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json",
           "Accept-Encoding": "identity"}

def get_market_snapshot(params):
    url = f"{BASE}/ClosingPrice/GetMarketWatch"
    last_error = None
    for attempt in range(4):
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=(8, 20))
            if response.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(0.75 * (2 ** attempt))
                continue
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            last_error = exc
            if attempt >= 3:
                raise
            time.sleep(0.75 * (2 ** attempt))
    raise RuntimeError(f"TSETMC market snapshot failed: {last_error}")

def main():
    all_rows = {}
    market_summaries = {}
    for market_code in (0, 1, 2, 4, 18):
        params = dict(PARAMS)
        params["market"] = str(market_code)
        payload = get_market_snapshot(params)
        rows = payload.get("marketwatch", [])
        if not isinstance(rows, list) or not rows:
            market_summaries[str(market_code)] = {"raw_rows": len(rows) if isinstance(rows, list) else -1,
                                                  "error": "empty_or_invalid"}
            continue
        stocks = [r for r in rows if str(r.get("yVal", r.get("yval", ""))).strip() == "300"]
        unique = {}
        for row in stocks:
            code = str(row.get("insCode", "")).strip()
            if code:
                unique[code] = row
                all_rows[code] = row
        market_summaries[str(market_code)] = {
            "raw_rows": len(rows),
            "yval_counts_all_instruments": dict(sorted(Counter(str(r.get("yVal", r.get("yval", "MISSING"))) for r in rows).items())),
            "flow_counts_all_instruments": dict(sorted(Counter(str(r.get("flow", "MISSING")) for r in rows).items())),
            "common_stock_yval_300_unique_inscodes": len(unique),
            "common_stock_flow_counts": dict(sorted(Counter(str(r.get("flow", "MISSING")) for r in unique.values()).items())),
        }

    stocks = list(all_rows.values())
    if not stocks:
        raise RuntimeError("No yVal=300 common stocks returned by any market parameter")

    def count(field):
        return dict(sorted(Counter(str(r.get(field) if r.get(field) not in (None, "") else "MISSING")
                                   for r in stocks).items()))
    suffix3 = [r for r in stocks if str(r.get("lva", "")).strip().endswith(("3", "۳", "٣"))]
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": f"{BASE}/ClosingPrice/GetMarketWatch",
        "requested_market_codes": [0, 1, 2, 4, 18],
        "per_market_parameter": market_summaries,
        "union_common_stock_yval_300_unique_inscodes": len(stocks),
        "union_flow_counts": count("flow"),
        "union_flow_title_counts": count("flowTitle"),
        "union_board_code_counts": count("cgrValCot"),
        "union_board_title_counts": count("cgrValCotTitle"),
        "suffix_3_candidate_count_not_excluded": len(suffix3),
        "suffix_3_examples": [str(r.get("lva", "")) for r in suffix3[:40]],
        "missing_flow_count": sum(1 for r in stocks if r.get("flow") in (None, "")),
        "missing_board_code_count": sum(1 for r in stocks if r.get("cgrValCot") in (None, "")),
    }
    out = Path("reports/universe_audit")
    out.mkdir(parents=True, exist_ok=True)
    (out / "universe_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    fields = sorted({key for row in stocks for key in row.keys()})
    with (out / "common_stocks_yval300.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(stocks)
    print("UNIVERSE_AUDIT_SUMMARY=" + json.dumps(summary, ensure_ascii=False), flush=True)

if __name__ == "__main__":
    main()
