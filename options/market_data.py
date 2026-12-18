"""TSETMC option-chain ingestion with conservative stale-quote handling."""
from __future__ import annotations
from datetime import datetime, time
import time as time_module
from typing import Any
from zoneinfo import ZoneInfo
import requests

BASE_URL = "https://cdn.tsetmc.com/api"
OPTION_CHAIN_PATH = "/Instrument/GetInstrumentOptionMarketWatch/0"
TEHRAN = ZoneInfo("Asia/Tehran")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36", "Accept": "application/json, text/plain, */*"}
TARGET_UNDERLYINGS = {"اهرم", "دوایکس", "نارنج", "نارنج اهرم", "موج", "توان"}

def normalize_fa(value: Any) -> str:
    return " ".join(str(value or "").strip().replace("ك", "ک").replace("ي", "ی").split())

def _positive(value: Any) -> float | None:
    try: number = float(value)
    except (TypeError, ValueError): return None
    return number if number > 0 else None

def _integer(value: Any) -> int | None:
    try: return int(float(value))
    except (TypeError, ValueError): return None

def _rows_from_payload(payload: Any) -> list[dict]:
    if isinstance(payload, list): return [r for r in payload if isinstance(r, dict)]
    if isinstance(payload, dict):
        for value in payload.values():
            if isinstance(value, list): return [r for r in value if isinstance(r, dict)]
    raise ValueError("Unexpected option-chain payload shape; refusing guessed fields")

def _parse_leg(row: dict, side: str) -> dict:
    volume = _integer(row.get(f"qTotTran5J_{side}")) or 0
    trades = _integer(row.get(f"zTotTran_{side}")) or 0
    bid_qty = _integer(row.get(f"qTitMeDem_{side}")) or 0
    ask_qty = _integer(row.get(f"qTitMeOf_{side}")) or 0
    traded = volume > 0 and trades > 0
    return {
        "symbol": normalize_fa(row.get(f"lVal18AFC_{side}")),
        "ins_code": str(row.get(f"insCode_{side}") or ""),
        "traded_today": traded,
        "last_rial": _positive(row.get(f"pDrCotVal_{side}")) if traded else None,
        "close_rial": _positive(row.get(f"pClosing_{side}")) if traded else None,
        "bid_rial": _positive(row.get(f"pMeDem_{side}")) if bid_qty > 0 else None,
        "bid_qty_contracts": bid_qty if bid_qty > 0 else 0,
        "ask_rial": _positive(row.get(f"pMeOf_{side}")) if ask_qty > 0 else None,
        "ask_qty_contracts": ask_qty if ask_qty > 0 else 0,
        "volume_contracts": volume, "trade_count": trades,
        "open_interest_contracts": _integer(row.get(f"oP_{side}")) or 0,
        "turnover_rial": _positive(row.get(f"qTotCap_{side}")) or 0,
    }

def parse_option_rows(rows: list[dict], now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(TEHRAN)
    parsed = []
    for row in rows:
        underlying = normalize_fa(row.get("lval30_UA") or row.get("lVal30_UA"))
        strike = _positive(row.get("strikePrice"))
        try: expiry = datetime.strptime(str(row.get("endDate") or ""), "%Y%m%d").date()
        except ValueError: continue
        if not underlying or strike is None: continue
        spot_close = _positive(row.get("pClosing_UA"))
        underlying_volume = _integer(row.get("qTotTran5J_UA")) or 0
        underlying_trades = _integer(row.get("zTotTran_UA")) or 0
        underlying_traded = underlying_volume > 0 and underlying_trades > 0
        spot_last = _positive(row.get("pDrCotVal_UA")) if underlying_traded else None
        parsed.append({
            "underlying": underlying, "underlying_code": str(row.get("uaInsCode") or ""),
            "underlying_close_rial": spot_close, "underlying_last_rial": spot_last,
            "underlying_traded_today": underlying_traded,
            "underlying_spot_rial": spot_last or spot_close,
            "strike_rial": strike, "expiry": expiry.isoformat(),
            "days_to_expiry": max(0, (expiry - now.date()).days),
            "contract_size_units": _integer(row.get("contractSize")),
            "call": _parse_leg(row, "C"), "put": _parse_leg(row, "P"),
            "quote_received_at": now.isoformat(),
        })
    return parsed

def fetch_option_chain(timeout: int = 15, attempts: int = 3) -> tuple[list[dict], dict]:
    if attempts < 1:
        raise ValueError("attempts must be at least one")
    response = None
    last_error = None
    for attempt in range(attempts):
        try:
            response = requests.get(
                BASE_URL + OPTION_CHAIN_PATH, headers=HEADERS,
                timeout=(5, timeout),
            )
            response.raise_for_status()
            break
        except requests.exceptions.RequestException as exc:
            last_error = exc
            if attempt + 1 >= attempts:
                raise
            time_module.sleep(2 ** attempt)
    if response is None:
        raise last_error or RuntimeError("option-chain request failed")
    rows = _rows_from_payload(response.json())
    parsed = parse_option_rows(rows)
    if not rows or not parsed: raise ValueError("No parseable contracts; refusing to emit signals")
    return parsed, {"endpoint": BASE_URL + OPTION_CHAIN_PATH, "http_status": response.status_code,
                    "raw_rows": len(rows), "parsed_pairs": len(parsed),
                    "received_at_tehran": datetime.now(TEHRAN).isoformat()}

def filter_target_underlyings(pairs: list[dict]) -> list[dict]:
    targets = {normalize_fa(x) for x in TARGET_UNDERLYINGS}
    return [p for p in pairs if normalize_fa(p["underlying"]) in targets]

def is_market_session(now: datetime | None = None) -> bool:
    local = (now or datetime.now(TEHRAN)).astimezone(TEHRAN)
    return local.weekday() in {5, 6, 0, 1, 2} and time(9, 0) <= local.time().replace(tzinfo=None) < time(12, 30)

def summarize_pairs(pairs: list[dict]) -> dict:
    selected = filter_target_underlyings(pairs)
    counts = {}
    for pair in selected: counts[pair["underlying"]] = counts.get(pair["underlying"], 0) + 1
    return {
        "target_underlyings_found": sorted(counts), "pair_count": len(selected), "pairs_by_underlying": counts,
        "executable_quote_legs": sum(int(pair[side][field] is not None) for pair in selected for side in ("call", "put") for field in ("bid_rial", "ask_rial")),
        "stale_or_untraded_legs": sum(int(not pair[side]["traded_today"]) for pair in selected for side in ("call", "put")),
    }
