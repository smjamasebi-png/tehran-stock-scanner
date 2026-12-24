#!/usr/bin/env python3
"""Bounded read-only probes for official TSETMC/TSE public routes."""
from __future__ import annotations

import json
import multiprocessing
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

TIMEOUT = 12
MAX_BYTES = 4 * 1024 * 1024
PARAMS = "&".join(f"paperTypes%5B{i}%5D={i + 1}" for i in range(9))
CDN = (
    "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch"
    "?market=0&industrialGroup=" + PARAMS
    + "&showTraded=false&withBestLimits=false&hEven=0&RefID=0"
)
TARGETS = (
    ("tsetmc_cdn_marketwatch", CDN, "json"),
    ("tsetmc_mirror_marketwatch", CDN.replace("cdn.tsetmc.com", "cdn10.tsetmc.com"), "json"),
    ("tsetmc_legacy_marketwatch", "https://old.tsetmc.com/tsev2/data/MarketWatchInit.aspx?h=0&r=0", "legacy"),
    ("tse_official_gateway", "https://webgw.tse.ir/InstrumentProvider/api/v1/MarketWatch/MarketWatchCash/fa", "json"),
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
    parts = text.split("@")
    return {"shape": "legacy_delimited", "at_sections": len(parts), "has_market_state": len(parts) >= 5}


def _worker(send_conn, name: str, url: str, expected: str) -> None:
    started = time.monotonic()
    item = {"name": name}
    try:
        request = Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; TehranScannerDiagnostics/1.0)",
            "Accept": "application/json,text/plain,*/*",
            "Accept-Encoding": "identity",
        })
        with urlopen(request, timeout=TIMEOUT) as response:
            body = response.read(MAX_BYTES + 1)
            item.update({
                "http_status": response.status,
                "final_host": response.url.split("/")[2],
                "content_type": response.headers.get("Content-Type"),
                "bytes_read_capped_4mb": len(body),
                **inspect_shape(body, expected),
            })
    except HTTPError as exc:
        item.update({"http_status": exc.code, "http_error": str(exc.reason)})
    except URLError as exc:
        item.update({"error_type": type(exc).__name__, "error": str(exc.reason)[:400]})
    except Exception as exc:
        item.update({"error_type": type(exc).__name__, "error": str(exc)[:400]})
    item["elapsed_seconds"] = round(time.monotonic() - started, 3)
    send_conn.send(item)
    send_conn.close()


def bounded_probe(name: str, url: str, expected: str) -> dict:
    ctx = multiprocessing.get_context("fork")
    receive, send = ctx.Pipe(duplex=False)
    process = ctx.Process(target=_worker, args=(send, name, url, expected), daemon=True)
    started = time.monotonic()
    process.start()
    send.close()
    process.join(TIMEOUT + 1)
    if process.is_alive():
        process.terminate()
        process.join(1)
        if process.is_alive():
            process.kill()
            process.join()
        receive.close()
        return {"name": name, "error_type": "HardTimeout", "error": "worker process terminated", "elapsed_seconds": round(time.monotonic() - started, 3)}
    if receive.poll():
        item = receive.recv()
        receive.close()
        item.setdefault("elapsed_seconds", round(time.monotonic() - started, 3))
        return item
    receive.close()
    return {"name": name, "error_type": "WorkerExit", "error": str(process.exitcode), "elapsed_seconds": round(time.monotonic() - started, 3)}


def main() -> int:
    results = [bounded_probe(*target) for target in TARGETS]
    summary = {
        "runner": "GitHub-hosted Linux",
        "credentials_used": False,
        "timeout_seconds_per_route": TIMEOUT,
        "timeout_enforcement": "killable_child_process",
        "probes": results,
        "http_reachable": sum("http_status" in item for item in results),
        "valid_marketwatch_shape": any(item.get("rows", 0) > 0 for item in results),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("## Market-data route diagnostics\n\n")
            handle.write("| Route | HTTP | Time (s) | Result |\n|---|---:|---:|---|\n")
            for item in results:
                status = item.get("http_status", item.get("error_type", "failed"))
                detail = item.get("rows", item.get("shape", item.get("error", "")))
                handle.write(f"| {item['name']} | {status} | {item.get('elapsed_seconds', '-')} | {detail} |\n")
            handle.write("\nNo credentials were used. A reachable endpoint is not a valid quote source until freshness and payload semantics are verified.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
