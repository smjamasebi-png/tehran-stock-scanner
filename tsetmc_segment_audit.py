"""Fast, bounded audit of main and auxiliary instrument boards for خودرو/شستا."""
import json
from datetime import datetime, timezone
from pathlib import Path
import requests

BASE = "https://cdn.tsetmc.com/api"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TARGETS = {"خودرو", "خودرو2", "خودرو3", "خودرو4", "شستا", "شستا2", "شستا3", "شستا4"}
OUT = Path("tsetmc_segment_audit.json")


def get(path):
    r = requests.get(f"{BASE}/{path}", headers=HEADERS, timeout=(8, 20))
    r.raise_for_status()
    return r.json()


def main():
    report = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "targets": [], "errors": []}
    payload = get("ClosingPrice/GetMarketWatch")
    rows = payload.get("marketwatch", [])
    for row in rows:
        symbol = str(row.get("lva", "")).strip()
        if symbol not in TARGETS:
            continue
        code = str(row.get("insCode", ""))
        item = {
            "symbol": symbol, "ins_code": code,
            "last": row.get("pDrCotVal"), "close": row.get("pcl"),
            "volume": row.get("qtj"), "value": row.get("qtc"),
            "trade_count": row.get("vc"),
        }
        try:
            daily = get(f"ClosingPrice/GetClosingPriceDailyList/{code}/1").get("closingPriceDaily", [])
            item["daily_latest"] = daily[-1] if daily else None
        except Exception as exc:
            item["daily_error"] = repr(exc)
        report["targets"].append(item)
        print(json.dumps(item, ensure_ascii=False, default=str), flush=True)
    found = {x["symbol"] for x in report["targets"]}
    report["missing_symbols"] = sorted(TARGETS - found)
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"found": sorted(found), "missing": report["missing_symbols"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
