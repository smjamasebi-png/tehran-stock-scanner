"""Audit TSETMC's live common-stock universe by market metadata."""
from __future__ import annotations

import csv
import json
import os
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

def main():
    response = requests.get(f"{BASE}/ClosingPrice/GetMarketWatch",
                            params=PARAMS, headers=HEADERS, timeout=(10, 30))
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("marketwatch", [])
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("TSETMC marketwatch response is empty or invalid")

    stocks = [r for r in rows if str(r.get("yVal", r.get("yval", ""))).strip() == "300"]
    unique = {}
    for row in stocks:
        code = str(row.get("insCode", "")).strip()
        if code:
            unique[code] = row
    stocks = list(unique.values())

    def count(field):
        return dict(sorted(Counter(str(r.get(field) if r.get(field) not in (None, "") else "MISSING")
                                   for r in stocks).items()))
    suffix3 = [r for r in stocks if str(r.get("lva", "")).strip().endswith(("3", "۳", "٣"))]
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": f"{BASE}/ClosingPrice/GetMarketWatch",
        "raw_marketwatch_rows": len(rows),
        "common_stock_yval_300_unique_inscodes": len(stocks),
        "flow_counts_yval_300": count("flow"),
        "flow_title_counts_yval_300": count("flowTitle"),
        "board_code_counts_yval_300": count("cgrValCot"),
        "board_title_counts_yval_300": count("cgrValCotTitle"),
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
