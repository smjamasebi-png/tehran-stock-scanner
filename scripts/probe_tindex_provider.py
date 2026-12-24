#!/usr/bin/env python3
"""Authenticated, read-only Tindex market-data qualification probe.

Reads TINDEX_API_TOKEN only from the environment. The token and raw payload are
never written to stdout, GitHub summaries, or artifacts.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from urllib.parse import quote

BASE = "https://tindex.app"
TIMEOUT_SECONDS = 12
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


def _get_json(path: str, token: str, opener=urllib.request.urlopen):
    request = urllib.request.Request(
        BASE + path,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "TehranStockScanner-TindexQualification/1.0",
        },
        method="GET",
    )
    try:
        with opener(request, timeout=TIMEOUT_SECONDS) as response:
            status = int(response.status)
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        body = exc.read(64 * 1024)
    except Exception as exc:
        return 0, None, type(exc).__name__
    if len(body) > MAX_RESPONSE_BYTES:
        return status, None, "response_too_large"
    try:
        return status, json.loads(body.decode("utf-8-sig")), None
    except Exception:
        return status, None, "invalid_json"


def inspect_provider(token: str, get_json=_get_json) -> dict:
    if not token:
        return {
            "status": "skipped_missing_secret",
            "provider": "Tindex",
            "secret_name": "TINDEX_API_TOKEN",
            "credentials_logged": False,
        }

    result = {
        "provider": "Tindex",
        "credentials_logged": False,
        "requests_made": 0,
    }

    # Validate the developer token against a currently documented endpoint.
    auth_status, auth_payload, auth_error = get_json("/api/public/categories", token)
    result["requests_made"] += 1
    auth_ok = bool(
        auth_status == 200
        and isinstance(auth_payload, dict)
        and auth_payload.get("success") is True
    )
    result["authentication_check"] = {
        "http_status": auth_status,
        "transport_error": auth_error,
        "success": auth_ok,
    }

    # Verify documented board/category endpoints separately from the withdrawn
    # stock screener route. These are indicator feeds, not proof of equity coverage.
    for label, path in (
        ("market_board", "/api/public/boards/market"),
        ("stock_energy_indicators", "/api/public/indicators/by-category/stock-energy"),
    ):
        board_status, board_payload, board_error = get_json(path, token)
        result["requests_made"] += 1
        entry = {
            "http_status": board_status,
            "transport_error": board_error,
            "success": bool(isinstance(board_payload, dict) and board_payload.get("success") is True),
        }
        if isinstance(board_payload, dict):
            data = board_payload.get("data")
            if isinstance(data, dict):
                rows = data.get("rows")
                if isinstance(rows, list):
                    entry["rows"] = len(rows)
                    entry["sample_fields"] = sorted(rows[0].keys()) if rows and isinstance(rows[0], dict) else []
            elif isinstance(data, list):
                entry["rows"] = len(data)
        result[label] = entry

    # Tindex's symbol reference still points to this stock-screener route.
    # Keep its result separate from authentication: HTTP 410 is not bad-token evidence.
    status, payload, error = get_json(
        "/api/public/stocks/by-category/stock-energy?page=1&per_page=5", token
    )
    result["requests_made"] += 1
    universe = {
        "http_status": status,
        "transport_error": error,
        "success": bool(isinstance(payload, dict) and payload.get("success") is True),
    }
    if isinstance(payload, dict):
        message = payload.get("message_en") or payload.get("message")
        if isinstance(message, str):
            universe["response_message"] = message[:240]
        data = payload.get("data")
        meta = payload.get("meta")
        if isinstance(data, list):
            universe["page_rows"] = len(data)
            universe["row_keys"] = sorted(data[0].keys()) if data and isinstance(data[0], dict) else []
            if data and isinstance(data[0], dict):
                universe["sample_slug_present"] = bool(data[0].get("slug"))
                universe["sample_ticker_present"] = bool(data[0].get("ticker"))
                universe["sample_ins_code_present"] = any(
                    key in data[0] for key in ("ins_code", "insCode", "instrument_id", "isin")
                )
                candidate = data[0].get("slug")
                if isinstance(candidate, str) and candidate.startswith("stock-"):
                    result["_sample_slug"] = candidate
        if isinstance(meta, dict):
            universe["meta"] = {
                key: meta.get(key)
                for key in ("total", "page", "per_page", "last_page", "has_more")
                if key in meta
            }
    result["universe"] = universe

    slug = result.pop("_sample_slug", None)
    if slug and status == 200 and universe["success"]:
        path = f"/api/public/indicators/{quote(slug, safe='')}/candles?range=3m&interval=daily"
        history_status, history_payload, history_error = get_json(path, token)
        result["requests_made"] += 1
        history = {
            "http_status": history_status,
            "transport_error": history_error,
            "success": bool(
                isinstance(history_payload, dict) and history_payload.get("success") is True
            ),
        }
        if isinstance(history_payload, dict) and isinstance(history_payload.get("data"), dict):
            data = history_payload["data"]
            lengths = {
                key: len(data[key])
                for key in ("t", "o", "h", "l", "c")
                if isinstance(data.get(key), list)
            }
            history.update({
                "series_lengths": lengths,
                "declared_count": data.get("count"),
                "unit": data.get("unit"),
                "source": data.get("source"),
                "all_ohlc_series_present": all(key in lengths for key in ("t", "o", "h", "l", "c")),
                "ohlc_lengths_equal": len(set(lengths.values())) == 1 if lengths else False,
                "partial_flags_present": isinstance(data.get("partial"), list),
            })
        result["sample_history"] = history
    else:
        result["sample_history"] = {
            "status": "not_attempted",
            "reason": "stock_universe_endpoint_not_successful_or_no_valid_stock_slug",
        }

    if auth_ok and status == 200 and universe["success"]:
        result["status"] = (
            "universe_and_history_sample_ok"
            if result["sample_history"].get("success")
            else "universe_ok_history_unverified"
        )
    elif auth_ok:
        result["status"] = "token_valid_stock_route_unavailable"
    else:
        result["status"] = "authentication_not_verified"

    return result


def main() -> int:
    result = inspect_provider(os.environ.get("TINDEX_API_TOKEN", "").strip())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write("## Tindex authenticated provider qualification\n\n")
            handle.write(f"- Status: `{result['status']}`\n")
            handle.write(f"- Requests made: {result.get('requests_made', 0)}\n")
            handle.write("- Token and raw response payload are never written to logs or artifacts.\n")
            handle.write("- Diagnostic-only: this does not activate a production data source.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
