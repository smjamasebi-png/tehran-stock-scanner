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
        # Ignore derivatives and unrelated instruments returned by broad text search.
        # A candidate qualifies only when its normalized ticker is exactly the
        # requested ticker, it belongs to a non-derivative market flow, and it
        # appears exactly once in the current MarketWatch snapshot.
        exact = [
            c for c in candidates
            if norm(c.get("symbol")) == norm(target["requested"])
            and c.get("flow") in (1, 2, 7)
            and c.get("marketwatch_matches") == 1
        ]
        item["exact_marketwatch_candidates"] = exact
        item["status"] = "unique_exact_marketwatch_match" if len(exact) == 1 else "needs_review"
    except Exception as exc:
        item["status"] = "search_error"
        item["error"] = f"{type(exc).__name__}: {exc}"
    results.append(item)
    time.sleep(0.7)

# Cross-check the selected symbols against TSETMC's dedicated fund registry.
# Keep the raw matched rows for manual review; do not infer a fund category from
# the search endpoint's text match alone.
fund_registry_audit = {
    "type_5_commodity": [], "type_6_stock": [], "errors": [],
    "diagnostics": {},
}
registry_terms = [norm(t["requested"]) for t in TARGETS]
registry_keywords = ["زعفران", "نهال", "سافرون"]
for fund_type, bucket in ((5, "type_5_commodity"), (6, "type_6_stock")):
    try:
        response = session.get(f"{BASE}/Fund/GetFunds/{fund_type}", timeout=(8, 25))
        response.raise_for_status()
        payload = response.json()
        fund_rows = payload.get("funds")
        if not isinstance(fund_rows, list):
            raise ValueError("funds missing or not a list")
        fund_registry_audit[bucket + "_count"] = len(fund_rows)

        # Preserve a compact schema/sample so a zero keyword match cannot be
        # mistaken for an empty registry response. Also inspect every textual
        # field for saffron/name keywords without assigning identity by itself.
        sample = []
        keyword_candidates = []
        for row in fund_rows:
            text_values = {
                key: value for key, value in row.items()
                if isinstance(value, (str, int, float)) and value not in (None, "")
            }
            serialized = norm(json.dumps(text_values, ensure_ascii=False))
            if len(sample) < 8:
                sample.append({
                    "keys": sorted(row.keys()),
                    "mfName": row.get("mfName"),
                    "regNo": row.get("regNo"),
                    "fundType": row.get("fundType"),
                    "fixIncome": row.get("fixIncome"),
                })
            if any(norm(keyword) in serialized for keyword in registry_keywords):
                keyword_candidates.append(row)
            if any(term and term in serialized for term in registry_terms):
                fund_registry_audit[bucket].append(row)

        fund_registry_audit["diagnostics"][str(fund_type)] = {
            "row_count": len(fund_rows),
            "sample": sample,
            "keyword_candidate_count": len(keyword_candidates),
            "keyword_candidates": keyword_candidates[:30],
            "payload_keys": sorted(payload.keys()),
        }
    except Exception as exc:
        fund_registry_audit["errors"].append({
            "fund_type": fund_type,
            "error": f"{type(exc).__name__}: {exc}",
        })

report = {
    "source": "TSETMC CDN API",
    "search_endpoint": "/Instrument/GetInstrumentSearch/{query}",
    "marketwatch_endpoint": "/ClosingPrice/GetMarketWatch",
    "marketwatch_rows": len(watch_rows),
    "targets": results,
    "fund_registry_audit": fund_registry_audit,
}
with open("tsetmc_fund_id_audit.json", "w", encoding="utf-8") as handle:
    json.dump(report, handle, ensure_ascii=False, indent=2)
print(json.dumps(report, ensure_ascii=False, indent=2))
