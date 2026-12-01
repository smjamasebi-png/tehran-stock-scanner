"""Audit TSETMC's live common-stock universe by market metadata."""
from __future__ import annotations

import csv
import difflib
import json
import re
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote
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
    all_instruments = {}
    market_summaries = {}
    for market_code in (0, 1, 2, 4, 18):
        params = dict(PARAMS)
        params["market"] = str(market_code)
        payload = get_market_snapshot(params)
        rows = payload.get("marketwatch", [])
        if isinstance(rows, list):
            for row in rows:
                code = str(row.get("insCode", "")).strip()
                if code:
                    all_instruments[code] = row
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

    # Capture fund-unit labels separately so the scanner classifier can be
    # calibrated against the actual TSETMC symbol/name fields, not guesses.
    yval303_rows = {}
    for market_code in (0,):
        params = dict(PARAMS)
        params["market"] = str(market_code)
        payload = get_market_snapshot(params)
        for row in payload.get("marketwatch", []):
            if str(row.get("yVal", row.get("yval", ""))).strip() == "303":
                code = str(row.get("insCode", "")).strip()
                if code:
                    yval303_rows[code] = row
    yval303_candidates = list(yval303_rows.values())

    # Probe the dedicated TSETMC Fund API; yVal=303 is not assumed to be a fund universe.
    fund_api_audit = {}
    fund_api_full = {}
    for fund_type in (0, 5, 6, 17):
        try:
            response = requests.get(
                f"{BASE}/Fund/GetFunds/{fund_type}",
                headers=HEADERS, timeout=(8, 20)
            )
            response.raise_for_status()
            payload = response.json()
            fund_items = payload.get("funds", []) if isinstance(payload, dict) else []
            if not isinstance(fund_items, list):
                fund_items = []
            fund_api_full[str(fund_type)] = fund_items
            fund_api_audit[str(fund_type)] = {
                "status": "available",
                "count": len(fund_items),
                "sample": fund_items[:5],
                "sample_fields": sorted({key for item in fund_items[:5] if isinstance(item, dict) for key in item.keys()}),
            }
        except Exception as exc:
            fund_api_audit[str(fund_type)] = {
                "status": "unavailable",
                "error": f"{type(exc).__name__}: {exc}",
            }

    # Probe how fund registration records connect to tradable instrument codes.
    fund_detail_probe = {}
    fund_search_probe = {}
    for fund_type, items in fund_api_full.items():
        for item in items[:3]:
            reg_no = item.get("regNo")
            if reg_no is None:
                continue
            try:
                detail_response = requests.get(
                    f"{BASE}/Fund/GetFundInDetail/{int(reg_no)}",
                    headers=HEADERS, timeout=(8, 20)
                )
                detail_response.raise_for_status()
                fund_detail_probe[str(reg_no)] = detail_response.json()
            except Exception as exc:
                fund_detail_probe[str(reg_no)] = {"error": f"{type(exc).__name__}: {exc}"}
            time.sleep(0.15)
    for term in ("اهرم", "زعفران", "صندوق سهامی", "صندوق کالایی", "صندوق", "سهامی", "سافرون"):
        try:
            search_response = requests.get(
                f"{BASE}/Instrument/GetInstrumentSearch/{term}",
                headers=HEADERS, timeout=(8, 20)
            )
            search_response.raise_for_status()
            fund_search_probe[term] = search_response.json()
        except Exception as exc:
            fund_search_probe[term] = {"error": f"{type(exc).__name__}: {exc}"}

    # Exact-name linkage audit across every Fund API type returned above.
    # Type 5 can contain non-saffron commodity funds, so this is discovery only:
    # no result is auto-classified or imported without independent type/market checks.
    def search_registered_fund(item, fund_type):
        fund_name = str(item.get("mfName") or item.get("name") or "").strip()
        reg_no = item.get("regNo")
        if not fund_name:
            return {"fund_api_type": fund_type, "regNo": reg_no, "fund_name": fund_name,
                    "status": "missing_name", "instrument_search": []}
        try:
            url = f"{BASE}/Instrument/GetInstrumentSearch/{quote(fund_name, safe='')}"
            response = requests.get(url, headers=HEADERS, timeout=(8, 20))
            response.raise_for_status()
            payload = response.json()
            rows = payload.get("instrumentSearch", []) if isinstance(payload, dict) else []
            if not isinstance(rows, list):
                rows = []
            fund_rows = [
                row for row in rows
                if "صندوق" in str(row.get("lVal30") or "")
                and str(row.get("flowTitle") or "") in ("بازار بورس", "بازار فرابورس", "بورس کالا")
            ]
            return {
                "fund_api_type": fund_type, "regNo": reg_no, "fund_name": fund_name,
                "status": "ok", "response_count": len(rows),
                "fund_instrument_count": len(fund_rows),
                "instrument_search": rows,
                "fund_instruments": fund_rows,
            }
        except Exception as exc:
            return {"fund_api_type": fund_type, "regNo": reg_no, "fund_name": fund_name,
                    "status": "error", "error": f"{type(exc).__name__}: {exc}",
                    "instrument_search": []}

    registered_fund_searches = []
    registered_fund_records = [
        (fund_type, item)
        for fund_type, items in fund_api_full.items()
        for item in items
    ]
    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = [
            executor.submit(search_registered_fund, item, fund_type)
            for fund_type, item in registered_fund_records
        ]
        for future in as_completed(futures):
            registered_fund_searches.append(future.result())
    registered_fund_searches.sort(
        key=lambda row: (str(row.get("fund_api_type", "")), str(row.get("fund_name", "")))
    )
    registered_fund_search_summary = {
        "registered_fund_records_all_api_types": len(registered_fund_records),
        "records_by_api_type": dict(sorted(Counter(
            str(row.get("fund_api_type", "MISSING")) for row in registered_fund_searches
        ).items())),
        "queries_succeeded": sum(row.get("status") == "ok" for row in registered_fund_searches),
        "queries_failed": sum(row.get("status") == "error" for row in registered_fund_searches),
        "funds_with_tradable_instrument_match": sum(row.get("fund_instrument_count", 0) > 0 for row in registered_fund_searches),
        "funds_without_tradable_instrument_match": sum(row.get("fund_instrument_count", 0) == 0 for row in registered_fund_searches),
        "instrument_rows_matched": sum(row.get("fund_instrument_count", 0) for row in registered_fund_searches),
        "matching_policy": "per-fund exact mfName query; keep only fund-named instruments on stock, OTC, or commodity markets; no fuzzy-name auto-import",
    }

    # Candidate linkage from registered fund names to tradable market-watch instruments.
    # This is an audit only: fuzzy matches are never auto-imported into the scanner.
    def normalize_fund_name(value):
        text = str(value or "").strip().replace("ي", "ی").replace("ك", "ک")
        text = re.sub(r"[^0-9A-Za-zآ-ی]+", " ", text)
        stop = {"صندوق", "سرمایه", "گذاری", "قابل", "معامله", "در", "اوراق", "بهادار", "سهامی", "سهامی", "کالای"}
        tokens = [token for token in text.split() if token not in stop]
        return " ".join(tokens)

    market_name_rows = []
    for row in all_instruments.values():
        market_name_rows.append({
            "insCode": str(row.get("insCode", "")).strip(),
            "symbol": str(row.get("lva", "")).strip(),
            "name": str(row.get("lvc", "")).strip(),
            "normalized": normalize_fund_name(row.get("lvc", "")),
        })
    fund_name_matches = []
    for fund_type, items in fund_api_full.items():
        for item in items:
            fund_name = str(item.get("mfName") or item.get("name") or "").strip()
            normalized = normalize_fund_name(fund_name)
            if not normalized:
                continue
            scored_matches = []
            for market_row in market_name_rows:
                candidate = market_row["normalized"]
                if not candidate:
                    continue
                if normalized == candidate:
                    score = 1.0
                elif normalized in candidate or candidate in normalized:
                    score = min(len(normalized), len(candidate)) / max(len(normalized), len(candidate))
                else:
                    score = difflib.SequenceMatcher(None, normalized, candidate).ratio()
                if score >= 0.62:
                    scored_matches.append((score, market_row))
            scored_matches.sort(key=lambda pair: pair[0], reverse=True)
            fund_name_matches.append({
                "fund_api_type": fund_type,
                "fund_name": fund_name,
                "regNo": item.get("regNo"),
                "fixIncome": item.get("fixIncome"),
                "matches": [
                    {"score": round(score, 4), "symbol": row["symbol"],
                     "insCode": row["insCode"], "market_name": row["name"]}
                    for score, row in scored_matches[:5]
                ],
            })

    def count(field):
        return dict(sorted(Counter(str(r.get(field) if r.get(field) not in (None, "") else "MISSING")
                                   for r in stocks).items()))
    suffix3 = [r for r in stocks if str(r.get("lva", "")).strip().endswith(("3", "۳", "٣"))]
    gateway_summary = {"status": "not_tested"}
    gateway_rows = []
    gateway_url = "https://webgw.tse.ir/InstrumentProvider/api/v1/MarketWatch/MarketWatchCash/fa"
    try:
        gateway_response = requests.get(gateway_url, headers=HEADERS, timeout=(8, 20))
        gateway_response.raise_for_status()
        gateway_payload = gateway_response.json()
        gateway_rows = gateway_payload.get("Items", []) if isinstance(gateway_payload, dict) else []
        if not isinstance(gateway_rows, list):
            raise ValueError("webgw Items is not a list")
        def gateway_count(field):
            return dict(sorted(Counter(str(row.get(field) if row.get(field) not in (None, "") else "MISSING")
                                       for row in gateway_rows).items()))
        gateway_summary = {
            "status": "available",
            "items": len(gateway_rows),
            "marketname_counts": gateway_count("marketname"),
            "markettypeid_counts": gateway_count("markettypeid"),
            "markettypename_counts": gateway_count("markettypename"),
            "boardname_counts": gateway_count("boardname"),
            "state_counts": gateway_count("statename"),
        }
    except Exception as exc:
        gateway_summary = {"status": "unavailable", "error": f"{type(exc).__name__}: {exc}"}

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": f"{BASE}/ClosingPrice/GetMarketWatch",
        "official_tse_gateway_cash_marketwatch": gateway_summary,
        "dedicated_fund_api": fund_api_audit,
        "registered_fund_instrument_search_all_api_types": registered_fund_search_summary,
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
        "yval303_unclassified_candidates": len(yval303_candidates),
        "yval303_symbol_samples": [str(r.get("lva", "")) for r in yval303_candidates[:80]],
        "yval303_name_samples": [str(r.get("lvc", "")) for r in yval303_candidates[:80]],
        "yval303_name_field_counts": dict(sorted(Counter(str(r.get("lvc") if r.get("lvc") not in (None, "") else "MISSING") for r in yval303_candidates).items())[:100]),
    }
    out = Path("reports/universe_audit")
    out.mkdir(parents=True, exist_ok=True)
    (out / "universe_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "fund_api_raw.json").write_text(json.dumps(fund_api_full, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "registered_fund_instrument_search_all_api_types.json").write_text(json.dumps(registered_fund_searches, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "fund_instrument_name_matches.json").write_text(json.dumps(fund_name_matches, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "fund_detail_probe.json").write_text(json.dumps(fund_detail_probe, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "fund_search_probe.json").write_text(json.dumps(fund_search_probe, ensure_ascii=False, indent=2), encoding="utf-8")
    all_fields = sorted({key for row in all_instruments.values() for key in row.keys()})
    with (out / "all_marketwatch_instruments.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=all_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_instruments.values())
    fields = sorted({key for row in stocks for key in row.keys()})
    with (out / "common_stocks_yval300.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(stocks)
    if yval303_candidates:
        candidate_fields = sorted({key for row in yval303_candidates for key in row.keys()})
        with (out / "yval303_unclassified_candidates.csv").open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=candidate_fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(yval303_candidates)
    if gateway_rows:
        gateway_fields = sorted({key for row in gateway_rows for key in row.keys()})
        with (out / "official_tse_gateway_cash.csv").open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=gateway_fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(gateway_rows)
    print("UNIVERSE_AUDIT_SUMMARY=" + json.dumps(summary, ensure_ascii=False), flush=True)

if __name__ == "__main__":
    main()
