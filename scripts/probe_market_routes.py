#!/usr/bin/env python3
"""Read-only official market-route probes with hard curl/process deadlines."""
from __future__ import annotations

import json
import os
import platform
import subprocess
import time

TIMEOUT = 10
MAX_BYTES = 4 * 1024 * 1024
PARAMS = "&".join(f"paperTypes%5B{i}%5D={i + 1}" for i in range(9))
CDN = (
    "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch"
    "?market=0&industrialGroup=&" + PARAMS
    + "&showTraded=false&withBestLimits=false&hEven=0&RefID=0"
)
TARGETS = (
    # Compare the exact historical no-query request shape with the current
    # parameterized request; transport diagnostics only.
    # Plain HTTP port-80 reachability check only; never used as production data.
    ("tsetmc_cdn_marketwatch_http_port80", "http://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch", "json"),
    ("tsetmc_legacy_marketwatch_http_port80", "http://old.tsetmc.com/tsev2/data/MarketWatchInit.aspx?h=0&r=0", "legacy"),
    ("tsetmc_cdn_marketwatch_no_query", "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch", "json"),
    ("tsetmc_cdn_marketwatch_ipv4", CDN, "json"),
    ("tsetmc_cdn_marketwatch_http1", CDN, "json"),
    ("tsetmc_legacy_marketwatch_ipv4", "https://old.tsetmc.com/tsev2/data/MarketWatchInit.aspx?h=0&r=0", "legacy"),
    ("tsetmc_cdn_marketwatch", CDN, "json"),
    # Repeat the production request with browser-like headers (including Referer/Origin)
    # to distinguish runner egress policy from an edge/WAF header requirement.
    ("tsetmc_cdn_marketwatch_browser_headers", CDN, "json"),
    ("tsetmc_mirror_marketwatch", CDN.replace("cdn.tsetmc.com", "cdn10.tsetmc.com"), "json"),
    # Legacy full-market Excel export; diagnostic only, never parsed as
    # production data until schema, identity and freshness are independently validated.
    ("tsetmc_legacy_marketwatch_plus_excel", "https://old.tsetmc.com/tsev2/excel/MarketWatchPlus.aspx?d=0", "legacy"),
    ("tsetmc_legacy_marketwatch", "https://old.tsetmc.com/tsev2/data/MarketWatchInit.aspx?h=0&r=0", "legacy"),
    # Historical TSEv2 and members-chart routes documented as legacy alternatives.
    # Plain HTTP is diagnostic-only; never use it for production market data.
    ("tsetmc_legacy_http_marketwatch_diagnostic_only", "http://old.tsetmc.com/tsev2/data/MarketWatchInit.aspx?h=0&r=0", "legacy"),
    ("tsetmc_legacy_http_history_diagnostic_only", "http://old.tsetmc.com/tsev2/data/InstTradeHistory.aspx?i=46348559193224090&Top=100&A=0", "delimited"),
    ("tsetmc_members_chart_history_diagnostic_only", "https://members.tsetmc.com/tsev2/chart/data/Financial.aspx?i=46348559193224090&t=ph&a=0", "delimited"),
    ("tse_official_gateway", "https://webgw.tse.ir/InstrumentProvider/api/v1/MarketWatch/MarketWatchCash/fa", "json"),
    # New official REST API announced by TSETMC. Documentation probes only:
    # no undocumented quote endpoint is inferred or used in production.
    ("tsetmc_rest_api_docs", "https://api.tsetmc.com/docs/", "legacy"),
    ("tsetmc_rest_api_openapi", "https://api.tsetmc.com/swagger/v1/swagger.json", "json"),
    ("tsetmc_rest_api_openapi_root", "https://api.tsetmc.com/openapi.json", "json"),
    # Public third-party candidate documented as free by its provider.
    # Diagnostic-only: schema, licensing, coverage, freshness and stability
    # must be independently reviewed before any production consideration.
    ("majidapi_stocks_candidate", "https://api.majidapi.ir/bourse?action=stocks", "json"),
    ("majidapi_last_trading_day_candidate", "https://api.majidapi.ir/bourse?action=lastTradingDay", "json"),
    # Tindex offers a free developer API token, but the token is user-owned.
    # Probe only host/API reachability without credentials; HTTP 401 is expected
    # until the owner supplies a token. This is not a production data source.
    ("tindex_api_control", "https://tindex.app/api/public/categories", "json"),
    # Connectivity controls only: these are not market-data fallbacks.
    ("github_api_control", "https://api.github.com/", "json"),
    # Official Tehran Stock Exchange historical-data portal, announced as free
    # with a 100-variable panel limit; landing-page probe only, no account actions.
    ("tse_tehran_database_portal", "https://www.tse.ir/tsedb/main-page", "legacy"),
    # Third-party FZTA advertises free CSV OHLCV history after account login;
    # diagnostic-only reachability, no credentials or automated downloads.
    ("fzta_market_data_landing", "https://fzta.trade/market-data", "legacy"),
    ("fzta_data_download_portal", "https://fzta.trade/data", "legacy"),
    ("tsetmc_web_control", "https://www.tsetmc.com/", "legacy"),
)


def inspect_shape(body: bytes, expected: str) -> dict:
    if expected == "json":
        try:
            payload = json.loads(body.decode("utf-8-sig"))
        except Exception as exc:
            return {"shape": "not_json", "parse_error": type(exc).__name__}
        if isinstance(payload, dict):
            result = {"shape": "json_object", "top_keys": list(payload)[:12]}
            for key in ("marketwatch", "data", "symbols", "result"):
                value = payload.get(key)
                if isinstance(value, list):
                    result.update({"rows_key": key, "rows": len(value)})
                    if value and isinstance(value[0], dict):
                        result["first_row_keys"] = list(value[0])[:20]
                    break
            return result
        if isinstance(payload, list):
            result = {"shape": "json_array", "rows": len(payload)}
            if payload and isinstance(payload[0], dict):
                result["first_row_keys"] = list(payload[0])[:20]
            return result
        return {"shape": type(payload).__name__}
    text = body.decode("utf-8", errors="replace")
    if expected == "delimited":
        rows = [line for line in text.replace("\r", "").split("\n") if line.strip()]
        return {"shape": "legacy_delimited_text", "record_count_hint": len(rows),
                "has_delimiter": any(";" in line or "," in line for line in rows[:5])}
    return {"shape": "legacy_delimited", "at_sections": len(text.split("@")), "has_market_state": len(text.split("@")) >= 5}


def classify_connectivity(http_status: int, curl_exit_code: int | None = None) -> str:
    """Separate transport failure from an HTTP response requiring app-level review."""
    if not http_status:
        return "transport_unreachable"
    if http_status in (401, 407):
        return "http_reachable_auth_required"
    if http_status == 403:
        return "http_reachable_access_denied"
    if 200 <= http_status < 300:
        return "http_reachable_success"
    if 300 <= http_status < 400:
        return "http_reachable_redirect"
    if 400 <= http_status < 500:
        return "http_reachable_client_error"
    if 500 <= http_status < 600:
        return "http_reachable_server_error"
    return "http_reachable_other"


def bounded_probe(name: str, url: str, expected: str) -> dict:
    started = time.monotonic()
    command = [
        "curl", "--silent", "--show-error", "--location",
        "--connect-timeout", str(TIMEOUT), "--max-time", str(TIMEOUT),
        "--max-filesize", str(MAX_BYTES),
        "-H", "User-Agent: Mozilla/5.0 (compatible; TehranScannerDiagnostics/1.0)",
        "-H", "Accept: application/json,text/plain,*/*",
        "-H", "Accept-Encoding: identity",
        "--write-out",
        "\n__META__%{http_code}\t%{url_effective}\t%{content_type}\t%{remote_ip}\t%{time_namelookup}\t%{time_connect}\t%{time_appconnect}",
        url,
    ]
    if name.endswith("_browser_headers"):
        command.extend([
            "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "-H", "Accept-Language: fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
            "-H", "Referer: https://www.tsetmc.com/",
            "-H", "Origin: https://www.tsetmc.com",
        ])
    if name.endswith("_ipv4"):
        command.insert(1, "-4")
    elif name.endswith("_http1"):
        command.insert(1, "--http1.1")
    try:
        completed = subprocess.run(command, capture_output=True, timeout=TIMEOUT + 2, check=False)
        output = completed.stdout
        marker = b"\n__META__"
        split_at = output.rfind(marker)
        if split_at >= 0:
            body = output[:split_at]
            meta = output[split_at + len(marker):].decode("utf-8", "replace").strip().split("\t")
        else:
            body, meta = output, []
        item = {
            "name": name,
            "role": ("connectivity_control" if name.endswith("_control") else ("diagnostic_only" if name.endswith("_diagnostic_only") else "market_data_route")),
            "curl_exit_code": completed.returncode,
        }
        if len(meta) >= 7:
            item.update({
                "http_status": int(meta[0] or 0),
                "final_url": meta[1],
                "content_type": meta[2],
                "remote_ip": meta[3] or None,
                "dns_seconds": float(meta[4] or 0),
                "tcp_connect_seconds": float(meta[5] or 0),
                "tls_handshake_seconds": float(meta[6] or 0),
            })
        if completed.returncode == 0:
            item.update(inspect_shape(body, expected))
        else:
            item["error"] = completed.stderr.decode("utf-8", "replace")[:400]
            item["error_type"] = "CurlError"
        item["connectivity_class"] = classify_connectivity(
            item.get("http_status", 0), completed.returncode
        )
        item["bytes_read"] = len(body)
        item["elapsed_seconds"] = round(time.monotonic() - started, 3)
        return item
    except subprocess.TimeoutExpired:
        return {
            "name": name,
            "role": ("connectivity_control" if name.endswith("_control") else ("diagnostic_only" if name.endswith("_diagnostic_only") else "market_data_route")),
            "error_type": "HardTimeout",
            "connectivity_class": "transport_unreachable",
            "error": "curl process killed after deadline",
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }


def main() -> int:
    results = [bounded_probe(*target) for target in TARGETS]
    summary = {
        "runner": platform.system().lower(),
        "credentials_used": False,
        "timeout_seconds_per_route": TIMEOUT,
        "timeout_enforcement": "curl_max_time_plus_subprocess_kill",
        "probes": results,
        "http_reachable": sum(item.get("http_status", 0) > 0 for item in results),
        "valid_marketwatch_shape": any(item.get("rows", 0) > 0 for item in results),
        "transport_unreachable_routes": sum(
            item.get("connectivity_class") == "transport_unreachable" for item in results
        ),
        "http_reachable_routes": sum(
            str(item.get("connectivity_class", "")).startswith("http_reachable")
            for item in results
        ),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("## Market-data route diagnostics\n\n")
            handle.write("| Route | HTTP | Time (s) | DNS (s) | TCP (s) | TLS (s) | Result |\n|---|---:|---:|---:|---:|---:|---|\n")
            for item in results:
                status = item.get("http_status", item.get("error_type", "failed"))
                detail = item.get("rows", item.get("shape", item.get("error", "")))
                handle.write(
                    f"| {item['name']} | {status} | {item.get('elapsed_seconds', '-')} | "
                    f"{item.get('dns_seconds', '-')} | {item.get('tcp_connect_seconds', '-')} | "
                    f"{item.get('tls_handshake_seconds', '-')} | {detail} |\n"
                )
            handle.write("\nNo credentials were used. A reachable endpoint is not a valid quote source until freshness and payload semantics are verified.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
