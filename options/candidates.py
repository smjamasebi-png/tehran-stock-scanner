"""Enumerate one-lot, defined-risk option structures from executable quotes."""
from __future__ import annotations
from itertools import combinations
from typing import Any
from .strategies import evaluate_defined_risk_strategy

CAPITAL_RIAL = 3_000_000_000  # 300m toman; source user configuration

def _leg(pair: dict, side: str, action: str) -> dict | None:
    quote = pair[side]
    price = quote["ask_rial"] if action == "buy" else quote["bid_rial"]
    qty = quote["ask_qty_contracts"] if action == "buy" else quote["bid_qty_contracts"]
    size = pair.get("contract_size_units")
    bid, ask = quote.get("bid_rial"), quote.get("ask_rial")
    # Crossed/locked markets are not accepted as executable observations.
    if bid is not None and ask is not None and bid >= ask:
        return None
    if not price or not qty or not size or size <= 0 or not quote.get("ins_code") or not quote.get("symbol"):
        return None
    return {
        "kind": side, "action": action, "strike": pair["strike_rial"],
        "entry_price": price, "contracts": 1, "contract_size": size,
        "symbol": quote["symbol"], "ins_code": quote["ins_code"],
        "quote_depth_raw": qty,
    }

def _make_candidate(name: str, pairs: list[dict], legs: list[dict | None], capital_rial: int) -> dict | None:
    if any(x is None for x in legs): return None
    legs = [x for x in legs if x is not None]
    # All legs must reference the same underlying/expiry and contract multiplier.
    first = pairs[0]
    if any(p["underlying_code"] != first["underlying_code"] or p["expiry"] != first["expiry"] for p in pairs): return None
    sizes = {x["contract_size"] for x in legs}
    if len(sizes) != 1: return None
    # A repeated short leg (e.g. the middle of a 1:-2:1 butterfly) must not
    # exceed the displayed raw depth. Depth units still require exchange-side
    # verification; use this only as a conservative availability gate.
    required_depth = {}
    available_depth = {}
    for leg in legs:
        key = (leg["ins_code"], leg["action"])
        required_depth[key] = required_depth.get(key, 0) + leg["contracts"]
        available_depth[key] = leg["quote_depth_raw"]
    if any(required_depth[k] > available_depth.get(k, 0) for k in required_depth):
        return None
    result = evaluate_defined_risk_strategy(legs)
    if not result.get("defined_risk"): return None
    debit_rial = -result["entry_cashflow_rial"]
    max_loss = abs(result["max_loss_rial"])
    if debit_rial <= 0 or max_loss <= 0 or max_loss > capital_rial: return None
    if result["max_profit_rial"] is not None and result["max_profit_rial"] <= 0: return None
    spot = first.get("underlying_spot_rial") or first.get("underlying_close_rial")
    if not spot or spot <= 0: return None
    return {
        "strategy": name, "underlying": first["underlying"],
        "underlying_code": first["underlying_code"], "expiry": first["expiry"],
        "days_to_expiry": first["days_to_expiry"], "spot_rial": spot,
        "spot_source": "traded_last" if first.get("underlying_traded_today") else "official_close_fallback",
        "quote_received_at": first.get("quote_received_at"),
        "contract_size_units": next(iter(sizes)), "legs": result["legs"],
        "entry_debit_rial": debit_rial, "max_loss_rial": max_loss,
        "max_profit_rial": result["max_profit_rial"],
        "max_profit_unlimited": result["max_profit_unlimited"],
        "breakeven_spots_rial": result["breakeven_spots_rial"],
        "capital_usage_one_lot_pct": round(max_loss / capital_rial * 100, 4),
        "probability_profit_pct": None, "probability_status": "unvalidated",
        "actionable_alert": False, "fees_and_slippage_included": False,
    }

def enumerate_defined_risk_candidates(pairs: list[dict], capital_rial: int = CAPITAL_RIAL) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict]] = {}
    for p in pairs:
        if p.get("days_to_expiry", 0) <= 0: continue
        groups.setdefault((p["underlying_code"], p["expiry"]), []).append(p)
    candidates = []
    seen = set()
    def add(name: str, refs: list[dict], legs: list[dict | None]) -> None:
        item = _make_candidate(name, refs, legs, capital_rial)
        if item is None: return
        key = (name, item["underlying_code"], item["expiry"], tuple((x["ins_code"], x["action"], x["contracts"]) for x in item["legs"]))
        if key not in seen:
            seen.add(key); candidates.append(item)
    for _, rows in groups.items():
        rows = sorted(rows, key=lambda x: x["strike_rial"])
        for p in rows:
            add("long_call", [p], [_leg(p, "call", "buy")])
            add("long_put", [p], [_leg(p, "put", "buy")])
            add("long_straddle", [p], [_leg(p, "call", "buy"), _leg(p, "put", "buy")])
        for lower, upper in combinations(rows, 2):
            if lower["strike_rial"] >= upper["strike_rial"]: continue
            add("bull_call_debit_spread", [lower, upper], [_leg(lower, "call", "buy"), _leg(upper, "call", "sell")])
            add("bear_put_debit_spread", [upper, lower], [_leg(upper, "put", "buy"), _leg(lower, "put", "sell")])
            spot = lower.get("underlying_spot_rial") or lower.get("underlying_close_rial") or 0
            if lower["strike_rial"] < spot < upper["strike_rial"]:
                add("long_strangle", [lower, upper], [_leg(lower, "put", "buy"), _leg(upper, "call", "buy")])
        for low, mid, high in combinations(rows, 3):
            if not (low["strike_rial"] < mid["strike_rial"] < high["strike_rial"]): continue
            call_legs = [_leg(low, "call", "buy"), _leg(mid, "call", "sell"), _leg(mid, "call", "sell"), _leg(high, "call", "buy")]
            put_legs = [_leg(high, "put", "buy"), _leg(mid, "put", "sell"), _leg(mid, "put", "sell"), _leg(low, "put", "buy")]
            add("call_debit_butterfly", [low, mid, high], call_legs)
            add("put_debit_butterfly", [high, mid, low], put_legs)
    return sorted(candidates, key=lambda x: (x["max_loss_rial"], x["underlying"], x["expiry"], x["strategy"]))
