"""Conservative Codal disclosure discovery for the Tehran stock screener.

This first integration discovers and classifies official filings. It deliberately
does not calculate fundamental scores from report titles or unparsed attachments.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

import requests

SEARCH_URL = "https://search.codal.ir/api/search/v2/q"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; TehranStockScanner/1.0)",
    "Accept": "application/json, text/plain, */*",
}
DEFAULT_CACHE = Path("reports/codal_filings_cache.json")
CACHE_TTL_SECONDS = 6 * 60 * 60
REQUEST_GAP_SECONDS = 2.2
_last_request_at = 0.0


def _as_bool(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if value in (1, "1", "true", "True", "TRUE"):
        return True
    if value in (0, "0", "false", "False", "FALSE"):
        return False
    return None


def _parse_xml_letters(payload: str) -> list[dict]:
    """Parse Codal's XML response variants without assuming a fixed namespace."""
    try:
        root = ET.fromstring(payload)
    except ET.ParseError:
        return []
    letters = []
    for node in root.iter():
        if node.tag.split("}")[-1].lower() != "codalletterheaderdto":
            continue
        item = {}
        for child in node.iter():
            key = child.tag.split("}")[-1]
            if child is not node and child.text:
                item[key] = child.text.strip()
        if item:
            letters.append(item)
    return letters


def parse_search_payload(payload) -> list[dict]:
    """Normalize JSON or XML Codal search responses to a list of letters."""
    if isinstance(payload, dict):
        letters = payload.get("Letters") or payload.get("letters") or []
        return [item for item in letters if isinstance(item, dict)]
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, str):
        try:
            return parse_search_payload(json.loads(payload))
        except (json.JSONDecodeError, TypeError):
            return _parse_xml_letters(payload)
    return []


def _letter_date(letter: dict) -> str:
    return str(letter.get("PublishDateTime") or letter.get("SentDateTime") or "")


def _classify_letter(letter: dict) -> str | None:
    title = str(letter.get("Title") or "")
    code = str(letter.get("LetterCode") or "")
    if "گزارش فعالیت ماهانه" in title or "فعالیت ماهانه" in title:
        return "monthly_activity"
    if (
        "صورت‌های مالی" in title or "صورت های مالی" in title
        or "صورت‌های مالی" in title
    ):
        return "financial_statements"
    return None


def _report_period_end(title: str) -> str | None:
    match = re.search(r"منتهی به\s*([0-9۰-۹]{4}/[0-9۰-۹]{2}/[0-9۰-۹]{2})", title)
    return match.group(1) if match else None


def normalize_filing(letter: dict) -> dict | None:
    kind = _classify_letter(letter)
    if kind is None:
        return None
    title = str(letter.get("Title") or "")
    return {
        "kind": kind,
        "tracing_no": letter.get("TracingNo"),
        "symbol": str(letter.get("Symbol") or ""),
        "company": str(letter.get("CompanyName") or ""),
        "title": title,
        "letter_code": str(letter.get("LetterCode") or ""),
        "published_at": _letter_date(letter),
        "period_end": _report_period_end(title),
        "is_audited": _as_bool(letter.get("IsAudited")),
        "is_estimate": _as_bool(letter.get("IsEstimate")),
        "has_excel": _as_bool(letter.get("HasExcel")),
        "has_pdf": _as_bool(letter.get("HasPdf")),
        "url": str(letter.get("Url") or ""),
        "excel_url": str(letter.get("ExcelUrl") or ""),
        "pdf_url": str(letter.get("PdfUrl") or ""),
        "attachment_url": str(letter.get("AttachmentUrl") or ""),
    }


def _cache_read(cache_path: Path) -> dict:
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _cache_write(cache_path: Path, cache: dict) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    temp = cache_path.with_suffix(cache_path.suffix + ".tmp")
    temp.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(cache_path)


def search_company_filings(
    symbol: str,
    *,
    session=None,
    cache_path: Path | str = DEFAULT_CACHE,
    now: float | None = None,
    use_cache: bool = True,
) -> dict:
    """Fetch one recent disclosure page and select latest monthly/financial reports.

    One request per issuer, with a six-hour local cache. Callers must throttle
    across symbols because Codal applies aggressive IP-level rate limiting.
    """
    global _last_request_at
    symbol = str(symbol or "").strip()
    if not symbol:
        return {"status": "invalid_symbol", "symbol": symbol, "filings": []}

    cache_path = Path(cache_path)
    cache = _cache_read(cache_path)
    current = time.time() if now is None else float(now)
    cached = cache.get(symbol)
    if use_cache and isinstance(cached, dict):
        age = current - float(cached.get("fetched_at", 0))
        if 0 <= age < CACHE_TTL_SECONDS:
            result = dict(cached.get("result") or {})
            result["cache_hit"] = True
            return result

    params = {
        "Audited": "true", "AuditorRef": "-1", "Category": "-1",
        "Childs": "true", "CompanyState": "-1", "CompanyType": "-1",
        "Consolidatable": "true", "IsNotAudited": "false", "Length": "-1",
        "LetterType": "-1", "Mains": "true", "NotAudited": "true",
        "NotConsolidatable": "true", "PageNumber": "1", "Publisher": "false",
        "Symbol": symbol, "TracingNo": "-1", "search": "true",
    }
    client = session or requests
    try:
        wait = REQUEST_GAP_SECONDS - (time.monotonic() - _last_request_at)
        if _last_request_at and wait > 0:
            time.sleep(wait)
        response = client.get(
            SEARCH_URL, params=params, headers=HEADERS, timeout=(8, 20)
        )
        _last_request_at = time.monotonic()
        if response.status_code == 429:
            result = {
                "status": "rate_limited", "symbol": symbol, "filings": [],
                "error": "Codal returned HTTP 429; stop further Codal requests for this run.",
            }
        else:
            response.raise_for_status()
            try:
                payload = response.json()
            except (ValueError, json.JSONDecodeError):
                payload = response.text
            raw_letters = parse_search_payload(payload)
            filings = [item for item in (normalize_filing(x) for x in raw_letters) if item]
            # Deduplicate the same tracing number and prefer the most recently
            # published version for each report period/kind.
            unique = {}
            for filing in filings:
                key = (filing["kind"], filing["period_end"] or filing["title"])
                old = unique.get(key)
                if old is None or filing["published_at"] >= old["published_at"]:
                    unique[key] = filing
            selected = list(unique.values())
            selected.sort(key=lambda x: (x["published_at"], x["period_end"] or ""), reverse=True)
            monthly = next((x for x in selected if x["kind"] == "monthly_activity"), None)
            statements = next((x for x in selected if x["kind"] == "financial_statements"), None)
            result = {
                "status": "available" if selected else "no_matching_reports",
                "symbol": symbol,
                "company": next((x["company"] for x in selected if x["company"]), ""),
                "latest_monthly_activity": monthly,
                "latest_financial_statements": statements,
                "filings": selected[:10],
                "reports_found": len(selected),
                "cache_hit": False,
            }
    except requests.RequestException as exc:
        result = {
            "status": "unavailable", "symbol": symbol, "filings": [],
            "error": f"{type(exc).__name__}: {exc}",
        }
    except Exception as exc:
        result = {
            "status": "parse_error", "symbol": symbol, "filings": [],
            "error": f"{type(exc).__name__}: {exc}",
        }

    if result["status"] in {"available", "no_matching_reports"}:
        cache[symbol] = {"fetched_at": current, "result": result}
        _cache_write(cache_path, cache)
    return result


def enrich_shortlist_with_codal(results: list[dict], limit: int = 20) -> dict:
    """Attach Codal filing metadata to the technical shortlist, without rescoring."""
    eligible = [
        item for item in results
        if item.get("score") is not None and item.get("symbol")
    ]
    eligible.sort(
        key=lambda item: (
            float(item.get("score") or 0),
            float(item.get("available_points") or 0),
        ),
        reverse=True,
    )
    checked = 0
    statuses = {}
    for item in eligible[:max(0, int(limit))]:
        symbol = str(item["symbol"])
        codal = search_company_filings(symbol)
        item["codal"] = codal
        statuses[codal["status"]] = statuses.get(codal["status"], 0) + 1
        checked += 1
        if codal["status"] in {"rate_limited", "unavailable", "parse_error"}:
            break
    return {
        "checked_symbols": checked,
        "statuses": statuses,
        "scope": "top technical shortlist only",
        "fundamental_score_applied": False,
        "note": (
            "Codal report discovery only. Financial ratios and production/sales "
            "metrics are not scored until report tables are parsed and reconciled."
        ),
    }
