"""Inspect all TSETMC instrument segments for selected issuers.

Diagnostic only. It discovers instrument variants via InstrumentSearch and records
identity metadata plus daily volume history; it does not change scanner ranking.
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE = "https://cdn.tsetmc.com/api"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
ISSUERS = ["خودرو", "شستا"]
OUT = Path("tsetmc_segment_audit.json")


def get_json(path):
    response = requests.get(f"{BASE}/{path}", headers=HEADERS, timeout=(8, 25))
    response.raise_for_status()
    return response.json()


def main():
    report = {
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "issuers": ISSUERS,
        "results": [],
        "errors": [],
    }
    for issuer in ISSUERS:
        print(f"[{issuer}] searching instrument variants", flush=True)
        try:
            search_payload = get_json(f"Instrument/GetInstrumentSearch/{issuer}")
            report["results"].append({
                "issuer": issuer,
                "search_payload": search_payload,
            })
            # Discover likely instrument records without assuming response key/schema.
            records = []
            if isinstance(search_payload, dict):
                for value in search_payload.values():
                    if isinstance(value, list):
                        records.extend(x for x in value if isinstance(x, dict))
            seen = set()
            for item in records:
                code = item.get("insCode") or item.get("inscode") or item.get("InsCode")
                if code is None or str(code) in seen:
                    continue
                seen.add(str(code))
                entry = {"search_record": item, "ins_code": str(code)}
                try:
                    entry["identity"] = get_json(f"Instrument/GetInstrumentIdentity/{code}")
                except Exception as exc:
                    entry["identity_error"] = repr(exc)
                try:
                    daily = get_json(f"ClosingPrice/GetClosingPriceDailyList/{code}/0")
                    entry["daily_payload"] = daily
                    rows = []
                    if isinstance(daily, dict):
                        for value in daily.values():
                            if isinstance(value, list):
                                rows.extend(x for x in value if isinstance(x, dict))
                    entry["latest_daily_rows"] = rows[-3:]
                except Exception as exc:
                    entry["daily_error"] = repr(exc)
                report["results"].append({"issuer": issuer, "instrument": entry})
                OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
                time.sleep(0.2)
        except Exception as exc:
            report["errors"].append({"issuer": issuer, "error": repr(exc)})
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"Saved {OUT}; issuer errors={len(report['errors'])}", flush=True)


if __name__ == "__main__":
    main()
