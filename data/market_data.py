
import requests
import pandas as pd
import math
import time

import json
import threading
from urllib.parse import quote
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# One reusable keep-alive session per worker thread; never share Session
# instances across concurrent workers.
_HTTP_LOCAL = threading.local()

def _get_http_session():
    session = getattr(_HTTP_LOCAL, "session", None)
    if session is None:
        session = requests.Session()
        retry = Retry(
            # Retry bounded connection/status failures, not stalled body reads.
            # A CDN Retry-After header must not hold the full-market run open.
            total=3, connect=3, read=0, status=2, backoff_factor=0.5,
            backoff_max=3,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset(("GET",)),
            respect_retry_after_header=False,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=4,
                              pool_maxsize=4, pool_block=True)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update(HEADERS)
        _HTTP_LOCAL.session = session
    return session

def _get_marketwatch_session():
    """Dedicated keep-alive session with no adapter retries for MarketWatch."""
    session = getattr(_HTTP_LOCAL, "marketwatch_session", None)
    if session is None:
        session = requests.Session()
        adapter = HTTPAdapter(
            max_retries=Retry(total=0, connect=0, read=0, status=0),
            pool_connections=2, pool_maxsize=2, pool_block=True,
        )
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update(HEADERS)
        _HTTP_LOCAL.marketwatch_session = session
    return session


def _http_get(url, *, timeout, endpoint, instrument=None, params=None, no_retry=False):
    """GET via a per-thread keep-alive session with bounded diagnostics."""
    started = time.monotonic()
    try:
        session = _get_marketwatch_session() if no_retry else _get_http_session()
        response = session.get(url, params=params, timeout=timeout)
        elapsed = time.monotonic() - started
        if elapsed >= 3.0:
            print("HTTP_TIMING: " + json.dumps({
                "endpoint": endpoint,
                "instrument": str(instrument) if instrument is not None else None,
                "elapsed_seconds": round(elapsed, 3),
                "status_code": int(response.status_code),
            }, ensure_ascii=False), flush=True)
        return response
    except requests.RequestException as exc:
        elapsed = time.monotonic() - started
        print("HTTP_ERROR: " + json.dumps({
            "endpoint": endpoint,
            "instrument": str(instrument) if instrument is not None else None,
            "elapsed_seconds": round(elapsed, 3),
            "error": f"{type(exc).__name__}: {exc}",
        }, ensure_ascii=False), flush=True)
        raise


BASE_URL = "https://cdn.tsetmc.com/api"
MIRROR_BASE_URL = "https://cdn10.tsetmc.com/api"

HEADERS = {
    # TSETMC endpoints may apply browser/WAF checks. Keep requests consistent
    # with the public website's observed browser request headers.
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.tsetmc.com/",
    "Origin": "https://www.tsetmc.com",
    # Avoid native gzip/deflate decompression on large TSETMC payloads.
    "Accept-Encoding": "identity",
}


def get_market_watch(instrument_types=(300,)):
    """دریافت فهرست ابزارها؛ پیش‌فرض فقط سهام عادی.

    Pass instrument_types=None to retrieve every instrument with yVal metadata,
    or an iterable such as (300, 302) to select explicit instrument families.
    """

    params = {
        "market": 0,
        "industrialGroup": "",
        **{f"paperTypes[{index}]": index + 1 for index in range(9)},
        "showTraded": "false",
        "withBestLimits": "false",
        "hEven": 0,
        "RefID": 0,
    }

    # Try the primary CDN first, then its documented mirror. A successful
    # lightweight health probe does not guarantee that the larger MarketWatch
    # payload will finish downloading. Each host gets at most two direct
    # attempts per cycle; after both hosts fail transiently, allow one short
    # second cycle to recover from a brief provider/network interruption.
    rows = None
    marketwatch_source = None
    last_error = None
    sources = (
        ("cdn.tsetmc.com", BASE_URL),
        ("cdn10.tsetmc.com", MIRROR_BASE_URL),
    )
    for cycle in range(2):
        cycle_had_transient_failure = False
        for source_name, base_url in sources:
            url = f"{base_url}/ClosingPrice/GetMarketWatch"
            source_error = None
            for attempt in range(2):
                try:
                    response = _http_get(
                        url, params=params, timeout=(5, 12),
                        endpoint=f"market_watch_{source_name}", no_retry=True,
                    )
                    response.raise_for_status()
                    payload = response.json()
                    candidate_rows = payload.get("marketwatch", []) if isinstance(payload, dict) else []
                    if not candidate_rows:
                        raise ValueError(f"{source_name} returned an empty MarketWatch.")
                    rows = candidate_rows
                    marketwatch_source = source_name
                    break
                except (requests.RequestException, ValueError, TypeError) as exc:
                    source_error = exc
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    is_transient = (
                        status in {429, 500, 502, 503, 504}
                        or isinstance(exc, (requests.Timeout, requests.ConnectionError))
                        or "readtimeout" in str(exc).lower()
                        or "read timed out" in str(exc).lower()
                        or "connecttimeout" in str(exc).lower()
                        or "connection timed out" in str(exc).lower()
                    )
                    cycle_had_transient_failure = cycle_had_transient_failure or is_transient
                    is_timeout = (
                        isinstance(exc, (requests.ReadTimeout, requests.ConnectTimeout))
                        or "readtimeout" in str(exc).lower()
                        or "read timed out" in str(exc).lower()
                        or "connecttimeout" in str(exc).lower()
                        or "connection timed out" in str(exc).lower()
                    )
                    if attempt == 0 and is_timeout:
                        print(
                            "MARKETWATCH_RETRY: "
                            + json.dumps({
                                "source": source_name,
                                "reason": "transient_connect_or_read_timeout",
                                "next_attempt": 2,
                                "cycle": cycle + 1,
                            }, ensure_ascii=False),
                            flush=True,
                        )
                        time.sleep(1.0)
                        continue
                    break
            if rows:
                break
            if source_error is not None:
                last_error = source_error
                print(
                    "MARKETWATCH_SOURCE_FAILED: "
                    + json.dumps({
                        "source": source_name,
                        "cycle": cycle + 1,
                        "error": f"{type(source_error).__name__}: {source_error}",
                    }, ensure_ascii=False),
                    flush=True,
                )
        if rows:
            break
        if cycle == 0 and cycle_had_transient_failure:
            print(
                "MARKETWATCH_FAILOVER_CYCLE_RETRY: "
                + json.dumps({
                    "reason": "both_sources_unavailable_or_transiently_failed",
                    "next_cycle": 2,
                    "delay_seconds": 5,
                    "max_cycles": 2,
                }, ensure_ascii=False),
                flush=True,
            )
            time.sleep(5.0)
            continue
        break

    if not rows:
        raise RuntimeError(
            "Both TSETMC MarketWatch sources failed or returned empty data; "
            "at most two bounded source cycles were allowed, with two direct attempts "
            "per host, 5s connect / 12s read timeouts, and no nested adapter retries; "
            f"last_error={type(last_error).__name__}: {last_error}"
        )

    df = pd.DataFrame(rows)
    df["marketwatch_source"] = marketwatch_source

    # yVal is TSETMC's instrument-type code. Fail closed if it is absent:
    # silently scanning all market instruments would mix stocks with rights,
    # funds, debt securities, and derivatives.
    if "yVal" not in df.columns:
        if "yval" in df.columns:
            df["yVal"] = df["yval"]
        else:
            raise ValueError(
                "TSETMC market-watch response has no yVal instrument-type field; "
                "refusing to rank mixed instrument types."
            )

    # TSETMC field semantics: pf=open/first, pcl/pc=closing,
    # pDrCotVal/pl=last traded. Never substitute opening price for last.
    if "pcl" not in df.columns and "pc" in df.columns:
        df["pcl"] = df["pc"]
    if "pDrCotVal" not in df.columns and "pl" in df.columns:
        df["pDrCotVal"] = df["pl"]
    required = ["insCode", "lva", "lvc", "pcl", "pf", "pDrCotVal", "py",
                "pmn", "pmx", "qtj", "qtc", "vc", "yVal"]
    optional_metadata = ["flow", "flowTitle", "csv", "cgrValCot",
                         "cgrValCotTitle", "hEven", "lastHEven",
                         "marketwatch_source"]
    for col in required:
        if col not in df.columns:
            df[col] = float("nan") if col in {
                "pcl", "pf", "pDrCotVal", "py"
            } else 0
    for col in optional_metadata:
        if col not in df.columns:
            df[col] = None

    df = df[required + optional_metadata].copy()
    df["yVal"] = pd.to_numeric(df["yVal"], errors="coerce")
    # Preserve instrument families when requested. The default remains
    # backwards-compatible: the existing technical stock screener receives
    # common shares only. None means return all typed instruments.
    if instrument_types is not None:
        allowed_types = tuple(int(value) for value in instrument_types)
        if not allowed_types:
            raise ValueError("instrument_types cannot be empty; use None for all types.")
        df = df[df["yVal"].isin(allowed_types)].copy()

    df = df.rename(columns={
        "insCode": "ins_code",
        "lva": "symbol",
        "lvc": "name",
        "pcl": "close",
        "pf": "open_price",
        "pDrCotVal": "last",
        "py": "previous_close",
        "pmn": "low",
        "pmx": "high",
        "qtj": "volume",
        "qtc": "value",
        "vc": "trades"
    })

    numeric_cols = [
        "close", "open_price", "last", "previous_close",
        "low", "high", "volume", "value", "trades"
    ]

    for col in numeric_cols:
        # Keep missing Market Watch prices as NaN. A zero/incomplete snapshot
        # must not hide an instrument whose daily history is still available.
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["ins_code"] = df["ins_code"].astype(str).str.strip()
    df["symbol"] = df["symbol"].astype(str).str.strip()
    df = df[df["ins_code"].ne("") & df["ins_code"].str.lower().ne("nan")].copy()
    df["marketwatch_price_status"] = "valid"
    incomplete_quote = (
        df["close"].isna() | df["close"].le(0)
        | df["last"].isna() | df["last"].le(0)
    )
    df.loc[incomplete_quote, "marketwatch_price_status"] = "incomplete_use_daily_history"

    return df.reset_index(drop=True)



def _http_get_with_read_timeout_retry(url, *, timeout, endpoint, instrument=None, params=None):
    """Retry one transient read timeout without retrying DNS or HTTP failures."""
    for attempt in range(2):
        try:
            return _http_get(
                url, timeout=timeout, endpoint=endpoint,
                instrument=instrument, params=params,
            )
        except requests.RequestException as exc:
            is_read_timeout = (
                isinstance(exc, requests.ReadTimeout)
                or "readtimeout" in str(exc).lower()
                or "read timed out" in str(exc).lower()
            )
            if attempt != 0 or not is_read_timeout:
                raise
            delay = 1.0
            print("HTTP_RETRY: " + json.dumps({
                "endpoint": endpoint,
                "instrument": str(instrument) if instrument is not None else None,
                "attempt": 1,
                "next_delay_seconds": delay,
                "reason": "transient_read_timeout",
            }, ensure_ascii=False), flush=True)
            time.sleep(delay)


def get_instrument_info(ins_code):
    """Fetch exact instrument metadata, retrying one transient read timeout."""
    code = str(ins_code).strip()
    if not code.isdigit():
        raise ValueError("ins_code must contain only digits")
    url = f"{BASE_URL}/Instrument/GetInstrumentInfo/{code}"
    response = _http_get_with_read_timeout_retry(
        url, timeout=(4, 8), endpoint="instrument_info", instrument=code
    )
    response.raise_for_status()
    payload = response.json()
    info = payload.get("instrumentInfo") if isinstance(payload, dict) else None
    if not isinstance(info, dict):
        raise ValueError("TSETMC instrumentInfo is missing or malformed")
    return info


def get_instrument_search(query):
    """Search TSETMC instruments by exact ticker text; caller must verify insCode."""
    encoded_query = quote(str(query).strip(), safe="")
    url = f"{BASE_URL}/Instrument/GetInstrumentSearch/{encoded_query}"
    response = _http_get(
        url, timeout=(3, 6), endpoint="instrument_search", instrument=query
    )
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("instrumentSearch", []) if isinstance(payload, dict) else []
    if not isinstance(rows, list):
        raise ValueError("TSETMC instrumentSearch is not a list.")
    return rows


def get_daily_history(ins_code, pause=0.2, preserve_invalid=False, retries=1):
    """دریافت و پاک‌سازی سابقه قیمت روزانه یک نماد"""

    if not isinstance(retries, int) or retries < 0 or retries > 3:
        raise ValueError("retries must be an integer between 0 and 3")

    url = (
        f"{BASE_URL}/ClosingPrice/"
        f"GetClosingPriceDailyList/{ins_code}/0"
    )

    # Bound each attempt and retry only transient connection/read timeouts.
    # This recovers occasional CDN stalls without retrying malformed payloads
    # or client-side HTTP errors and keeps the total request budget bounded.
    response = None
    for attempt in range(retries + 1):
        try:
            response = _http_get(
                url, timeout=(5, 12), endpoint="daily_history",
                instrument=ins_code, no_retry=True,
            )
            response.raise_for_status()
            break
        except (requests.Timeout, requests.ConnectionError) as exc:
            if attempt >= retries:
                raise
            delay = 0.5 * (2 ** attempt)
            print("HTTP_RETRY: " + json.dumps({
                "endpoint": "daily_history",
                "instrument": str(ins_code),
                "attempt": attempt + 1,
                "next_delay_seconds": delay,
                "error": f"{type(exc).__name__}: {exc}",
            }, ensure_ascii=False), flush=True)
            time.sleep(delay)

    data = response.json()
    rows = data.get("closingPriceDaily", [])

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)

    required = [
        "dEven", "pClosing", "pDrCotVal",
        "priceMax", "priceMin", "priceFirst", "qTotTran5J", "priceYesterday"
    ]

    for col in required:
        if col not in df.columns:
            df[col] = float("nan") if col in ("priceFirst", "priceYesterday") else 0

    df = df[required].copy()

    df = df.rename(columns={
        "dEven": "date",
        "pClosing": "close",
        "pDrCotVal": "last",
        "priceMax": "high",
        "priceMin": "low",
        "priceFirst": "open",
        "qTotTran5J": "volume",
        "priceYesterday": "price_yesterday"
    })

    numeric_cols = ["close", "last", "high", "low", "open", "volume", "price_yesterday"]

    for col in numeric_cols:
        converted = pd.to_numeric(df[col], errors="coerce")
        # Audit mode keeps missing/non-numeric values as NaN so they remain
        # distinguishable from genuine zero values. Normal mode is unchanged.
        df[col] = converted if preserve_invalid else converted.fillna(0)

    df["date"] = pd.to_numeric(df["date"], errors="coerce")

    # Keep the unfiltered response when running data-quality audits.
    # The default path retains the historical behavior for existing callers.
    if not preserve_invalid:
        df = df[
            (df["date"] > 0) &
            (df["close"] > 0) &
            (df["high"] > 0) &
            (df["low"] > 0) &
            (df["volume"] > 0)
        ].copy()

    df = df.sort_values("date", na_position="last").reset_index(drop=True)

    if pause:
        time.sleep(pause)

    return df



def get_index_history(ins_code):
    """Fetch and normalize daily TSETMC index history (not stock closing-price history)."""
    from data.benchmark import normalize_index_history

    code = str(ins_code).strip()
    if not code.isdigit():
        raise ValueError("index ins_code must contain only digits")
    url = f"{BASE_URL}/Index/GetIndexB2History/{code}"
    response = _http_get(
        url, timeout=(5, 15), endpoint="index_history", instrument=code
    )
    response.raise_for_status()
    payload = response.json()
    return normalize_index_history(payload, code)


def get_current_trade_history(ins_code, *, timeout=(5, 15)):
    """Fetch the last-session trade rows from TSETMC Trade/GetTrade/{insCode}.

    This endpoint is distinct from GetTradeHistory, which requires an explicit
    historical date. The caller must still verify each row's dEven against the
    intended session and reconcile canceled/unknown rows against daily volume.
    """
    code = str(ins_code).strip()
    if not code.isdigit():
        raise ValueError("ins_code must contain only digits")
    url = f"{BASE_URL}/Trade/GetTrade/{code}"
    response = _http_get_with_read_timeout_retry(
        url, timeout=timeout, endpoint="current_trade", instrument=code
    )
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("trade", []) if isinstance(payload, dict) else []
    if not isinstance(rows, list):
        raise ValueError("TSETMC trade payload is not a list")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("TSETMC current trade row is not an object")
        returned_code = row.get("insCode")
        if returned_code is not None and str(returned_code).strip() != code:
            raise ValueError(
                f"TSETMC current trade identity mismatch: requested={code}, returned={returned_code}"
            )
    return rows


def get_trade_history(ins_code, date, mode="false", *, timeout=(8, 20), retries=3):
    """Fetch raw TSETMC trade details for one instrument and trading date.

    The endpoint mode is explicit because true/false produce different row
    granularities. Callers must reconcile the returned rows before using them.
    Timeout and retry count are configurable so bounded diagnostic samples can
    use a shorter request budget without weakening the main audit defaults.
    """
    normalized_mode = str(mode).strip().lower()
    if normalized_mode not in {"true", "false"}:
        raise ValueError("mode must be 'true' or 'false'")
    date_text = str(date).strip()
    if not date_text.isdigit():
        raise ValueError("date must contain only digits (YYYYMMDD)")
    if not isinstance(retries, int) or retries < 0 or retries > 5:
        raise ValueError("retries must be an integer between 0 and 5")
    if (
        not isinstance(timeout, (tuple, list)) or len(timeout) != 2
        or any(not math.isfinite(float(value)) or float(value) <= 0 for value in timeout)
    ):
        raise ValueError("timeout must contain positive connect and read timeouts")
    url = (
        f"{BASE_URL}/Trade/GetTradeHistory/"
        f"{ins_code}/{date_text}/{normalized_mode}"
    )
    # TSETMC CDN occasionally returns transient 502/503/504 responses.
    # Retry only transient transport/server failures; never hide client errors.
    transient_statuses = {429, 500, 502, 503, 504}
    response = None
    for attempt in range(retries + 1):
        try:
            response = _http_get(url, timeout=tuple(timeout), endpoint="trade_history", instrument=ins_code, no_retry=True)
            if response.status_code in transient_statuses and attempt < retries:
                time.sleep(0.5 * (2 ** attempt))
                continue
            response.raise_for_status()
            break
        except requests.RequestException as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status not in transient_statuses or attempt >= retries:
                raise
            time.sleep(0.5 * (2 ** attempt))
    if response is None:
        raise requests.RequestException("TSETMC trade-history request failed after retries")
    payload = response.json()
    rows = payload.get("tradeHistory", [])
    if not isinstance(rows, list):
        raise ValueError("tradeHistory is not a list")
    return rows


def get_client_type_all():
    """Fetch the bulk TSETMC individual/legal investor snapshot once per run."""
    url = f"{BASE_URL}/ClientType/GetClientTypeAll"
    response = _http_get(url, timeout=(8, 25), endpoint="client_type")
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("clientTypeAllDto", [])
    if not isinstance(rows, list):
        raise ValueError("TSETMC clientTypeAllDto is not a list.")
    if not rows:
        raise ValueError("TSETMC returned an empty client-type snapshot.")
    return pd.DataFrame(rows)



def get_corporate_action_events():
    """Fetch TSETMC bulk price-adjustment and share-change events by market flow.

    The event APIs are provider-reported and may have incomplete historical
    coverage. Failures are retained per endpoint so the scanner can fall back
    to priceYesterday diagnostics without claiming official completeness.
    """
    index = {}
    counts = {"price_adjustments": 0, "share_changes": 0}
    errors = []
    for flow in (1, 2):
        requests_to_make = (
            ("price_adjustments", f"{BASE_URL}/ClosingPrice/GetPriceAdjustByFlow/{flow}/100000", "priceAdjust"),
            ("share_changes", f"{BASE_URL}/Instrument/GetInstrumentShareChangeByFlow/{flow}/7", "instrumentShareChange"),
        )
        for kind, url, key in requests_to_make:
            try:
                response = _http_get(url, timeout=(8, 25), endpoint=kind)
                response.raise_for_status()
                payload = response.json()
                rows = payload.get(key, [])
                if not isinstance(rows, list):
                    raise ValueError(f"{key} is not a list")
                for row in rows:
                    instrument = row.get("instrument") if isinstance(row.get("instrument"), dict) else {}
                    ins_code = str(
                        row.get("insCode") or instrument.get("insCode") or ""
                    ).strip()
                    if not ins_code:
                        continue
                    bucket = index.setdefault(ins_code, {
                        "price_adjustments": [], "share_changes": []
                    })
                    bucket[kind].append(row)
                    counts[kind] += 1
            except Exception as exc:
                errors.append({
                    "kind": kind, "flow": flow,
                    "error": f"{type(exc).__name__}: {exc}",
                })
    # Deduplicate repeated provider records before sharing them with workers.
    for bucket in index.values():
        for kind in ("price_adjustments", "share_changes"):
            unique, seen = [], set()
            for row in bucket[kind]:
                if kind == "price_adjustments":
                    key = (
                        row.get("dEven"), row.get("pClosing"),
                        row.get("pClosingNotAdjusted"),
                    )
                else:
                    key = (
                        row.get("dEven"), row.get("numberOfShareOld"),
                        row.get("numberOfShareNew"),
                    )
                if key not in seen:
                    seen.add(key)
                    unique.append(row)
            bucket[kind] = unique
    return {
        "events_by_ins_code": index,
        "status": "available" if not errors else ("partial" if index else "unavailable"),
        "source_counts": counts,
        "instrument_count": len(index),
        "errors": errors,
    }



def get_closing_price_info(ins_code):
    """Fetch the authoritative per-instrument closing/last-trade snapshot.

    MarketWatch has intermittently returned zero pDrCotVal for actively
    traded shares. This endpoint is used as a bounded fallback, and callers
    must still validate the returned instrument/date/prices before use.
    """
    code = str(ins_code).strip()
    if not code.isdigit():
        raise ValueError("ins_code must contain only digits")
    url = f"{BASE_URL}/ClosingPrice/GetClosingPriceInfo/{code}"
    response = _http_get(
        url, timeout=(5, 12), endpoint="closing_price_info", instrument=code
    )
    response.raise_for_status()
    payload = response.json()
    info = payload.get("closingPriceInfo") if isinstance(payload, dict) else None
    if not isinstance(info, dict):
        raise ValueError("TSETMC closingPriceInfo is missing or malformed")
    return info
