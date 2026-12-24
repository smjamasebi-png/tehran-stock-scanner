#!/usr/bin/env python3
"""Read-only, bounded connectivity/schema probe for the official TSE web gateway.

This is diagnostic only. It never writes to the scanner's production data path,
never emits quote values or full payloads, and never authorizes live fallback use.
"""
from __future__ import annotations

import json
import os
import multiprocessing
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

BASE = "https://webgw.tse.ir"
TIMEOUT_SECONDS = 10
MAX_BYTES = 20 * 1024 * 1024
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.tse.ir/",
    "Origin": "https://www.tse.ir",
    "Accept-Encoding": "identity",
}
TARGETS = (
    ("market_date", "/api/v1/PublicData/MarketDate/fa", "list"),
    ("marketwatch_cash", "/InstrumentProvider/api/v1/MarketWatch/MarketWatchCash/fa", "Items"),
    ("marketwatch_etf", "/InstrumentProvider/api/v1/MarketWatch/MarketWatchEtf/fa", "Items"),
)


def summarize_payload(payload: object, expected: str) -> dict:
    result = {"json_valid": True, "root_type": type(payload).__name__}
    if expected == "list":
        rows = payload if isinstance(payload, list) else None
    else:
        rows = payload.get(expected) if isinstance(payload, dict) else None
        result["root_keys"] = sorted(str(k) for k in payload.keys())[:40] if isinstance(payload, dict) else []
    result["collection_type"] = type(rows).__name__ if rows is not None else "missing"
    result["row_count"] = len(rows) if isinstance(rows, list) else None
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        result["first_row_keys"] = sorted(str(k) for k in rows[0].keys())[:80]
        ids = []
        for row in rows:
            if isinstance(row, dict):
                value = row.get("instrumentId") or row.get("insCode")
                if value is not None:
                    ids.append(str(value).strip())
        result["identity_field_observed"] = bool(ids)
        result["identity_count"] = len(ids)
        result["unique_identity_count"] = len(set(ids))
        result["duplicate_identity_count"] = len(ids) - len(set(ids))
    else:
        result["first_row_keys"] = []
        result["identity_field_observed"] = False
        result["identity_count"] = 0
        result["unique_identity_count"] = 0
        result["duplicate_identity_count"] = 0
    return result


def _probe_once(name: str, path: str, expected: str) -> dict:
    url = BASE + path
    started = time.monotonic()
    record = {
        "name": name,
        "url": url,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "unknown",
    }
    try:
        request = urllib.request.Request(url, headers=HEADERS, method="GET")
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_BYTES + 1)
            record.update({
                "http_status": int(response.status),
                "content_type": response.headers.get("Content-Type"),
                "server_date": response.headers.get("Date"),
                "final_host": urlparse(response.geturl()).hostname,
                "bytes_read": len(body),
            })
        if len(body) > MAX_BYTES:
            record.update({"status": "response_too_large", "json_valid": False})
        else:
            try:
                payload = json.loads(body.decode("utf-8-sig"))
                record.update(summarize_payload(payload, expected))
                record["status"] = (
                    "schema_observed"
                    if record.get("row_count") is not None
                    else "unexpected_schema"
                )
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                record.update({"status": "non_json_response", "parse_error": type(exc).__name__})
    except urllib.error.HTTPError as exc:
        record.update({
            "status": "http_error",
            "http_status": int(exc.code),
            "content_type": exc.headers.get("Content-Type") if exc.headers else None,
        })
    except urllib.error.URLError as exc:
        reason = exc.reason
        is_timeout = isinstance(reason, (TimeoutError, socket.timeout))
        record.update({
            "status": "timeout" if is_timeout else "network_error",
            "network_error_type": type(reason).__name__,
            "network_error": str(reason)[:300],
        })
    except (TimeoutError, socket.timeout) as exc:
        record.update({"status": "timeout", "network_error_type": type(exc).__name__})
    except Exception as exc:  # diagnostics must preserve later probes
        record.update({"status": "probe_error", "error_type": type(exc).__name__, "error": str(exc)[:300]})
    record["elapsed_seconds"] = round(time.monotonic() - started, 3)
    return record



def _probe_child(send_conn, name: str, path: str, expected: str) -> None:
    try:
        send_conn.send(_probe_once(name, path, expected))
    except BaseException as exc:
        send_conn.send({
            "name": name,
            "url": BASE + path,
            "status": "probe_error",
            "error_type": type(exc).__name__,
            "error": str(exc)[:300],
        })
    finally:
        send_conn.close()


def probe(name: str, path: str, expected: str) -> dict:
    """Run each request in a killable child process to bound DNS/TCP stalls."""
    context = multiprocessing.get_context("fork")
    receive_conn, send_conn = context.Pipe(duplex=False)
    process = context.Process(
        target=_probe_child,
        args=(send_conn, name, path, expected),
        daemon=True,
    )
    started = time.monotonic()
    process.start()
    send_conn.close()
    process.join(TIMEOUT_SECONDS + 1)
    if process.is_alive():
        process.terminate()
        process.join(1)
        if process.is_alive():
            process.kill()
            process.join()
        receive_conn.close()
        return {
            "name": name,
            "url": BASE + path,
            "status": "timeout",
            "timeout_seconds": TIMEOUT_SECONDS,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "termination": "worker_process_killed",
        }
    if receive_conn.poll():
        result = receive_conn.recv()
        receive_conn.close()
        result.setdefault("elapsed_seconds", round(time.monotonic() - started, 3))
        return result
    receive_conn.close()
    return {
        "name": name,
        "url": BASE + path,
        "status": "worker_exit_without_result",
        "worker_exit_code": process.exitcode,
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }


def main() -> int:
    started = datetime.now(timezone.utc).isoformat()
    results = [probe(*target) for target in TARGETS]
    report = {
        "schema_version": 1,
        "diagnostic_only": True,
        "production_fallback_authorized": False,
        "started_at_utc": started,
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "runner_region_not_assumed": True,
        "timeout_seconds_per_endpoint": TIMEOUT_SECONDS,
        "timeout_enforcement": "killable_child_process",
        "results": results,
    }
    Path("reports").mkdir(exist_ok=True)
    Path("reports/webgw_connectivity_probe.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# Official TSE web gateway connectivity probe",
        "",
        f"- Completed (UTC): {report['completed_at_utc']}",
        "- Diagnostic only; no quote values or raw market payloads are stored.",
        "- A successful HTTP/schema response is not proof of freshness, completeness, identity reconciliation, or permission to use as a production fallback.",
        "",
        "| Endpoint | Result | HTTP | Rows | Unique IDs | Time (s) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for item in results:
        lines.append(
            f"| {item['name']} | {item['status']} | {item.get('http_status', '—')} | "
            f"{item.get('row_count', '—')} | {item.get('unique_identity_count', '—')} | "
            f"{item['elapsed_seconds']} |"
        )
    lines += ["", "## Interpretation", ""]
    if all(item["status"] == "schema_observed" and (item.get("row_count") or 0) > 0 for item in results[1:]):
        lines.append("The cash and ETF endpoints returned non-empty, parseable collections from this runner. This is only a transport/schema signal; do not promote the gateway to production without multi-session freshness, identity, coverage, and price-semantic reconciliation.")
    else:
        lines.append("At least one market-watch endpoint did not return a non-empty parseable collection. Inspect the JSON artifact for HTTP/DNS/TCP/timeout details. Do not retry repeatedly or substitute cached quotes.")
    summary = "\n".join(lines) + "\n"
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(summary)
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
