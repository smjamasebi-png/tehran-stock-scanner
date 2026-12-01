import json
import time
import unicodedata
from urllib.parse import quote

import requests

BASE = "https://cdn.tsetmc.com/api"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Accept-Encoding": "identity"}
TARGETS = [
    {"category": "equity", "requested": "اطلس", "query": "اطلس"},
    {"category": "equity", "requested": "آگاس", "query": "آگاس"},
    {"category": "equity", "requested": "آساس", "query": "آساس"},
    {"category": "equity", "requested": "آتیمس", "query": "آتیمس"},
    {"category": "equity", "requested": "ارزش", "query": "ارزش"},
    {"category": "equity", "requested": "کاریس", "query": "کاریس"},
    {"category": "equity", "requested": "پالایش", "query": "پالایش"},
    {"category": "equity", "requested": "جوانه کوچک", "query": "جوانه"},
    {"category": "saffron", "requested": "نهال", "query": "نهال"},
    {"category": "saffron", "requested": "سافرون", "query": "سافرون"},
]

def norm(value):
    text = unicodedata.normalize("NFKC", str(value or "")).strip()
    return "".join(text.replace("ي", "ی").replace("ك", "ک").split())

session = requests.Session()
session.headers.update(HEADERS)

watch_response = session.get(
    f"{BASE}/ClosingPrice/GetMarketWatch",
    params={"market": 0, "paperTypes[0]": 1, "paperTypes[1]": 2,
            "paperTypes[2]": 3, "paperTypes[3]": 4, "paperTypes[4]": 5,
            "paperTypes[5]": 6, "paperTypes[6]": 7, "paperTypes[7]": 8,
            "paperTypes[8]": 9, "showTraded": "false",
            "withBestLimits": "false", "hEven": 0, "RefID": 0},
    timeout=(8, 25),
)
watch_response.raise_for_status()
watch_payload = watch_response.json()
watch_rows = watch_payload.get("marketwatch", [])
if not isinstance(watch_rows, list) or not watch_rows:
    raise RuntimeError("MarketWatch returned no instrument rows")
watch_by_code = {}
for row in watch_rows:
    code = str(row.get("insCode", "")).strip()
    if code:
        watch_by_code.setdefault(code, []).append(row)

results = []
for target in TARGETS:
    item = dict(target)
    try:
        response = session.get(
            f"{BASE}/Instrument/GetInstrumentSearch/{quote(target['query'], safe='')}",
            timeout=(8, 20),
        )
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("instrumentSearch")
        if not isinstance(rows, list):
            raise ValueError("instrumentSearch missing or not a list")
        # Keep all candidates: do not guess among similar names.
        candidates = []
        for row in rows:
            code = str(row.get("insCode", "")).strip()
            candidates.append({
                "insCode": code,
                "symbol": row.get("lVal18AFC"),
                "name": row.get("lVal30"),
                "flow": row.get("flow"),
                "flowTitle": row.get("flowTitle"),
                "marketwatch_matches": len(watch_by_code.get(code, [])),
            })
        item["candidates"] = candidates
        item["status"] = "unique_marketwatch_match" if sum(
            1 for c in candidates if c["marketwatch_matches"] > 0
        ) == 1 else "needs_review"
    except Exception as exc:
        item["status"] = "search_error"
        item["error"] = f"{type(exc).__name__}: {exc}"
    results.append(item)
    time.sleep(0.7)

report = {
    "source": "TSETMC CDN API",
    "search_endpoint": "/Instrument/GetInstrumentSearch/{query}",
    "marketwatch_endpoint": "/ClosingPrice/GetMarketWatch",
    "marketwatch_rows": len(watch_rows),
    "targets": results,
}
with open("tsetmc_fund_id_audit.json", "w", encoding="utf-8") as handle:
    json.dump(report, handle, ensure_ascii=False, indent=2)
print(json.dumps(report, ensure_ascii=False, indent=2))
