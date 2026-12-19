
import requests
import pandas as pd
import time

import json
import threading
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
            # Keep adapter-level read retries disabled. The outer MarketWatch
            # loop below handles only explicitly recognized read timeouts, with
            # at most three total request rounds and short fixed cooldowns.
            # Never honor an untrusted/very long Retry-After supplied by the CDN.
            # Market Watch is the single critical universe snapshot.
            # Allow a few short retries for transient CDN 5xx/429 responses,
            # while keeping response-body reads non-retryable and bounded.
            total=4, connect=2, read=0, status=3, backoff_factor=0.5,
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
    """Dedicated session with adapter retries disabled; outer loop owns retries."""
    session = getattr(_HTTP_LOCAL, "marketwatch_session", None)
    if session is None:
        session = requests.Session()
        adapter = HTTPAdapter(
            max_retries=Retry(total=0, connect=0, read=0, status=0),
            pool_connections=2,
            pool_maxsize=2,
            pool_block=True,
        )
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update(HEADERS)
        _HTTP_LOCAL.marketwatch_session = session
    return session


def _http_get(url, *, timeout, endpoint, instrument=None, no_retry=False):
    """GET via a per-thread keep-alive session with bounded diagnostics."""
    started = time.monotonic()
    try:
        session = _get_marketwatch_session() if no_retry else _get_http_session()
        response = session.get(url, timeout=timeout)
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

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
    # Diagnostic safeguard: request an uncompressed response to reduce one
    # possible native decoding path. This is not a proven root-cause fix:
    # the captured SIGSEGV stack showed pandas reset_index/nanops frames.
    "Accept-Encoding": "identity",
}


def get_market_watch(instrument_types=(300,)):
    """دریافت فهرست ابزارها؛ پیش‌فرض فقط سهام عادی.

    Pass instrument_types=None to retrieve every instrument with yVal metadata,
    or an iterable such as (300, 302) to select explicit instrument families.
    """

    url = f"{BASE_URL}/ClosingPrice/GetMarketWatch"

    # Keep both connection and response waits bounded. A scalar timeout can
    # permit a slow connection phase to consume the full allowance separately.
    # A single CDN outage should not abort the entire scan. The adapter above
    # already retries a few short 5xx/429 responses; this outer, bounded retry
    # adds two cooldown rounds for a market-wide snapshot only.
    response = None
    for attempt, cooldown in enumerate((0, 5, 15), start=1):
        try:
            if cooldown:
                print(
                    "MARKET_WATCH_RETRY_ROUND: "
                    + json.dumps({"attempt": attempt, "cooldown_seconds": cooldown}),
                    flush=True,
                )
                time.sleep(cooldown)
            response = _http_get(
                url, timeout=(5, 15), endpoint="market_watch", no_retry=True
            )
            response.raise_for_status()
            break
        except requests.RequestException as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            message = str(exc).lower()
            transient = (
                status in {429, 500, 502, 503, 504}
                or isinstance(exc, requests.Timeout)
                or "read timed out" in message
                or any(
                    marker in message
                    for marker in (
                        "too many 429", "too many 500", "too many 502",
                        "too many 503", "too many 504",
                    )
                )
            )
            if not transient or attempt == 3:
                raise
            print(
                "MARKET_WATCH_TRANSIENT_FAILURE: "
                + json.dumps({
                    "attempt": attempt,
                    "status_code": status,
                    "error_type": type(exc).__name__,
                }),
                flush=True,
            )
    if response is None:
        raise RuntimeError("Market-watch request did not produce a response.")

    data = response.json()
    rows = data.get("marketwatch", [])

    if not rows:
        raise ValueError("فهرست بازار خالی است.")

    df = pd.DataFrame(rows)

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

    # TSETMC price semantics: pf=first/open, pcl/pc=pClosing,
    # pDrCotVal/pl=last traded price. Never substitute pf for last.
    if "pcl" not in df.columns and "pc" in df.columns:
        df["pcl"] = df["pc"]
    if "pDrCotVal" not in df.columns and "pl" in df.columns:
        df["pDrCotVal"] = df["pl"]
    required = ["insCode", "lva", "lvc", "pcl", "pf", "pDrCotVal", "py",
                "pmn", "pmx", "qtj", "qtc", "vc", "yVal"]
    optional_metadata = ["flow", "flowTitle", "csv", "cgrValCot", "cgrValCotTitle",
                         "hEven", "lastHEven"]
    for col in required:
        if col not in df.columns:
            df[col] = float("nan") if col in {"pcl", "pf", "pDrCotVal", "py"} else 0
    for col in optional_metadata:
        if col not in df.columns:
            df[col] = None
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


def get_instrument_search(query: str) -> pd.DataFrame:
    """Search TSETMC instrument identities by exact Persian/English name or symbol."""
    from urllib.parse import quote

    query = str(query or "").strip()
    if not query:
        return pd.DataFrame()
    url = f"{BASE_URL}/Instrument/GetInstrumentSearch/{quote(query, safe='')}"
    response = _http_get(url, timeout=(5, 15), endpoint="instrument_search", instrument=query)
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("instrumentSearch") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ValueError("TSETMC Instrument/GetInstrumentSearch response has no instrumentSearch list.")
    return pd.DataFrame(rows)


def get_funds_by_type(fund_type: int) -> pd.DataFrame:
    """Fetch TSETMC's dedicated fund registry for a verified fund category.

    Current observed type codes used by the scanner: 5=commodity funds,
    6=stock funds. This endpoint is separate from MarketWatch yVal values.
    """
    fund_type = int(fund_type)
    if fund_type not in {5, 6}:
        raise ValueError("Only verified target fund types 5 (commodity) and 6 (stock) are supported.")
    url = f"{BASE_URL}/Fund/GetFunds/{fund_type}"
    response = _http_get(url, timeout=(5, 15), endpoint="fund_list", instrument=fund_type)
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("funds") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ValueError(f"TSETMC Fund/GetFunds/{fund_type} response has no funds list.")
    return pd.DataFrame(rows)


def get_daily_history(ins_code, pause=0.2, preserve_invalid=False):
    """دریافت و پاک‌سازی سابقه قیمت روزانه یک نماد"""

    url = (
        f"{BASE_URL}/ClosingPrice/"
        f"GetClosingPriceDailyList/{ins_code}/0"
    )

    # Bound connection/read time so a single slow symbol cannot stall the
    # complete market scan for an excessive period.
    response = _http_get(url, timeout=(5, 15), endpoint="daily_history", instrument=ins_code)
    response.raise_for_status()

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


def get_trade_history(ins_code, date, mode="false"):
    """Fetch raw TSETMC trade details for one instrument and trading date.

    The endpoint mode is explicit because true/false produce different row
    granularities. Callers must reconcile the returned rows before using them.
    """
    normalized_mode = str(mode).strip().lower()
    if normalized_mode not in {"true", "false"}:
        raise ValueError("mode must be 'true' or 'false'")
    date_text = str(date).strip()
    if not date_text.isdigit():
        raise ValueError("date must contain only digits (YYYYMMDD)")
    url = (
        f"{BASE_URL}/Trade/GetTradeHistory/"
        f"{ins_code}/{date_text}/{normalized_mode}"
    )
    # TSETMC CDN occasionally returns transient 502/503/504 responses.
    # Retry only transient transport/server failures; never hide client errors.
    transient_statuses = {429, 500, 502, 503, 504}
    response = None
    for attempt in range(4):
        try:
            response = _http_get(url, timeout=(8, 20), endpoint="trade_history", instrument=ins_code)
            if response.status_code in transient_statuses and attempt < 3:
                time.sleep(0.5 * (2 ** attempt))
                continue
            response.raise_for_status()
            break
        except requests.RequestException as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status not in transient_statuses or attempt >= 3:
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
