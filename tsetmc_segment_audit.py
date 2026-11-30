"""Bounded identity and trade-volume audit for issuer market-watch segments."""
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import requests
from data.trade_history import reconcile_trade_history

BASE = "https://cdn.tsetmc.com/api"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TARGETS = {"خودرو", "خودرو2", "خودرو3", "خودرو4", "شستا", "شستا2", "شستا3", "شستا4"}
AUDIT_DATE = "20261129"
OUT = Path("tsetmc_segment_audit.json")


def get(path):
    r = requests.get(f"{BASE}/{path}", headers=HEADERS, timeout=(8, 25))
    r.raise_for_status()
    return r.json()


def main():
    report = {"started_at_utc": datetime.now(timezone.utc).isoformat(),
              "audit_date": AUDIT_DATE, "targets": [], "errors": []}
    rows = get("ClosingPrice/GetMarketWatch").get("marketwatch", [])
    for row in rows:
        symbol = str(row.get("lva", "")).strip()
        if symbol not in TARGETS:
            continue
        code = str(row.get("insCode", ""))
        item = {"symbol": symbol, "ins_code": code,
                "marketwatch": {k: row.get(k) for k in ("pDrCotVal","pcl","qtj","qtc","vc")}}
        for label, path in (
            ("identity", f"Instrument/GetInstrumentIdentity/{code}"),
            ("daily", f"ClosingPrice/GetClosingPriceDailyList/{code}/0"),
        ):
            try:
                payload = get(path)
                item[label] = payload
                if label == "daily":
                    daily_rows = payload.get("closingPriceDaily", [])
                    matching = [x for x in daily_rows if str(x.get("dEven")) == AUDIT_DATE]
                    item["daily_audit_row"] = matching[-1] if matching else (daily_rows[-1] if daily_rows else None)
            except Exception as exc:
                item[label + "_error"] = repr(exc)
        try:
            trade_rows = get(f"Trade/GetTradeHistory/{code}/{AUDIT_DATE}/false").get("tradeHistory", [])
            rec = reconcile_trade_history(trade_rows, daily_volume=(item.get("daily_audit_row") or {}).get("qTotTran5J"))
            item["trade_history_audit"] = {
                "raw_rows": rec["raw_row_count"], "unique_rows": rec["unique_row_count"],
                "exact_duplicates": rec["exact_duplicate_rows"],
                "status_counts": rec["status_row_counts"],
                "status_volume_sums": rec["status_volume_sums"],
                "missing_volume_rows": rec["missing_volume_rows"],
                "status_complete": rec["status_complete"],
                "valid_volume_matches_daily": rec["valid_volume_matches_daily"],
                "valid_volume_minus_daily": rec["valid_volume_minus_daily"],
                "canceled_field_values": dict(Counter(str(x.get("canceled")) for x in trade_rows)),
                "row_fields": sorted({k for x in trade_rows if isinstance(x, dict) for k in x}),
                "sample_rows": trade_rows[:2],
            }
        except Exception as exc:
            item["trade_history_error"] = repr(exc)
        report["targets"].append(item)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(json.dumps({"symbol": symbol, "ins_code": code,
                          "identity_loaded": "identity" in item,
                          "trade_audit": item.get("trade_history_audit", item.get("trade_history_error"))},
                         ensure_ascii=False, default=str), flush=True)
    found = {x["symbol"] for x in report["targets"]}
    report["missing_symbols"] = sorted(TARGETS - found)
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"found": sorted(found), "missing": report["missing_symbols"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
