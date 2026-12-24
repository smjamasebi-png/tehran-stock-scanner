#!/usr/bin/env python3
"""Read-only official TSE gateway probe with hard curl/process deadlines."""
from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://webgw.tse.ir"
TIMEOUT_SECONDS = 10
MAX_BYTES = 20 * 1024 * 1024
TARGETS = (
    ("market_date", "/api/v1/PublicData/MarketDate/fa", "list"),
    ("marketwatch_cash", "/InstrumentProvider/api/v1/MarketWatch/MarketWatchCash/fa", "Items"),
    ("marketwatch_etf", "/InstrumentProvider/api/v1/MarketWatch/MarketWatchEtf/fa", "Items"),
)
HEADERS = (
    "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
    "Accept: application/json,text/plain,*/*",
    "Accept-Language: fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer: https://www.tse.ir/",
    "Origin: https://www.tse.ir",
    "Accept-Encoding: identity",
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
        result.update({
            "first_row_keys": [],
            "identity_field_observed": False,
            "identity_count": 0,
            "unique_identity_count": 0,
            "duplicate_identity_count": 0,
        })
    return result


def probe(name: str, path: str, expected: str) -> dict:
    url = BASE + path
    started = time.monotonic()
    command = [
        "curl", "--silent", "--show-error", "--location",
        "--connect-timeout", str(TIMEOUT_SECONDS),
        "--max-time", str(TIMEOUT_SECONDS),
        "--max-filesize", str(MAX_BYTES),
    ]
    for header in HEADERS:
        command.extend(["-H", header])
    command.extend([
        "--write-out", "\\n__META__%{http_code}\\t%{content_type}\\t%{url_effective}",
        url,
    ])
    record = {
        "name": name,
        "url": url,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    try:
        completed = subprocess.run(
            command, capture_output=True, timeout=TIMEOUT_SECONDS + 2, check=False
        )
        output = completed.stdout
        marker = b"\\n__META__"
        split_at = output.rfind(marker)
        if split_at >= 0:
            body = output[:split_at]
            meta = output[split_at + len(marker):].decode("utf-8", "replace").strip().split("\\t")
        else:
            body, meta = output, []
        record["bytes_read"] = len(body)
        record["curl_exit_code"] = completed.returncode
        if len(meta) >= 3:
            record.update({
                "http_status": int(meta[0] or 0),
                "content_type": meta[1],
                "final_url": meta[2],
            })
        if completed.returncode == 0 and record.get("http_status") == 200:
            try:
                payload = json.loads(body.decode("utf-8-sig"))
                record.update(summarize_payload(payload, expected))
                record["status"] = "schema_observed" if record.get("row_count") is not None else "unexpected_schema"
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                record.update({"status": "non_json_response", "parse_error": type(exc).__name__})
        elif completed.returncode == 0:
            record.update({"status": "http_error", "http_error": completed.stderr.decode("utf-8", "replace")[:300]})
        else:
            error = completed.stderr.decode("utf-8", "replace")[:300]
            record.update({
                "status": "timeout" if completed.returncode == 28 else "network_error",
                "network_error_type": "CurlError",
                "network_error": error,
            })
    except subprocess.TimeoutExpired:
        record.update({
            "status": "timeout",
            "network_error_type": "HardTimeout",
            "network_error": "curl process killed after endpoint deadline",
        })
    record["elapsed_seconds"] = round(time.monotonic() - started, 3)
    return record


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
        "timeout_enforcement": "curl_max_time_plus_subprocess_kill",
        "results": results,
    }
    Path("reports").mkdir(exist_ok=True)
    Path("reports/webgw_connectivity_probe.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8"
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
            f"| {item['name']} | {item.get('status', 'unknown')} | {item.get('http_status', '—')} | "
            f"{item.get('row_count', '—')} | {item.get('unique_identity_count', '—')} | "
            f"{item['elapsed_seconds']} |"
        )
    lines += ["", "## Interpretation", ""]
    if all(item.get("status") == "schema_observed" and (item.get("row_count") or 0) > 0 for item in results[1:]):
        lines.append("The cash and ETF endpoints returned non-empty, parseable collections from this runner. This is only a transport/schema signal; do not promote the gateway to production without multi-session freshness, identity, coverage, and price-semantic reconciliation.")
    else:
        lines.append("At least one market-watch endpoint did not return a non-empty parseable collection. Inspect the JSON artifact for HTTP/DNS/TCP/timeout details. Do not retry repeatedly or substitute cached quotes.")
    summary = "\\n".join(lines) + "\\n"
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(summary)
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
