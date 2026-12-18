"""Exact expiry payoff and conservative probability-gating primitives."""
from __future__ import annotations
import math
from typing import Any


def _leg_intrinsic(kind: str, strike: float, spot: float) -> float:
    if kind == "call": return max(spot - strike, 0.0)
    if kind == "put": return max(strike - spot, 0.0)
    raise ValueError("leg kind must be call or put")


def _profit_at(legs: list[dict], terminal_spot: float, fee_per_contract: float) -> float:
    total = 0.0
    for leg in legs:
        qty, size = int(leg["contracts"]), int(leg["contract_size"])
        premium, strike = float(leg["entry_price"]), float(leg["strike"])
        sign = 1.0 if leg["action"] == "buy" else -1.0
        intrinsic = _leg_intrinsic(leg["kind"], strike, terminal_spot)
        total += sign * (intrinsic - premium) * qty * size
        total -= fee_per_contract * qty
    return total


def evaluate_defined_risk_strategy(legs: list[dict], *, fee_per_contract: float = 0.0) -> dict[str, Any]:
    """Compute expiry P&L exactly at all kinks; reject unbounded downside or malformed legs.

    Entry prices must already be executable: ask for buys and bid for sells.
    All premiums/strikes are rial per underlying unit; contract_size is underlying
    units per contract. Fees are per contract per leg (entry+exit assumption is
    caller-configurable and must be documented in the final report).
    """
    if not legs: raise ValueError("at least one leg is required")
    clean = []
    for leg in legs:
        kind, action = str(leg.get("kind", "")).lower(), str(leg.get("action", "")).lower()
        if kind not in {"call", "put"} or action not in {"buy", "sell"}:
            raise ValueError("invalid option kind/action")
        strike, price = float(leg["strike"]), float(leg["entry_price"])
        qty, size = int(leg["contracts"]), int(leg["contract_size"])
        if strike <= 0 or price <= 0 or qty <= 0 or size <= 0:
            raise ValueError("strike, executable premium, quantity and contract size must be positive")
        clean.append({**leg, "kind": kind, "action": action, "strike": strike,
                      "entry_price": price, "contracts": qty, "contract_size": size})

    strikes = sorted({0.0, *(float(x["strike"]) for x in clean)})
    # Piecewise-linear P&L reaches finite extrema at strike kinks or S=0.
    values = [(s, _profit_at(clean, s, fee_per_contract)) for s in strikes]
    slope_inf = sum(
        (1 if x["action"] == "buy" else -1) * x["contracts"] * x["contract_size"]
        for x in clean if x["kind"] == "call"
    )
    if slope_inf < 0:
        return {"defined_risk": False, "rejection_reason": "unbounded_loss_as_underlying_rises"}
    max_loss = min(v for _, v in values)
    max_profit_unlimited = slope_inf > 0
    max_profit = None if max_profit_unlimited else max(v for _, v in values)

    # Find exact zero crossings in every linear interval, including the final ray.
    roots = []
    knots = sorted({0.0, *(x["strike"] for x in clean)})
    for left, right in zip(knots, knots[1:]):
        yl, yr = _profit_at(clean, left, fee_per_contract), _profit_at(clean, right, fee_per_contract)
        if yl == 0: roots.append(left)
        if yl * yr < 0: roots.append(left + (0 - yl) * (right - left) / (yr - yl))
    last = knots[-1]
    y_last = _profit_at(clean, last, fee_per_contract)
    if y_last == 0: roots.append(last)
    if slope_inf > 0 and y_last < 0: roots.append(last + (-y_last / slope_inf))
    return {
        "defined_risk": True, "max_loss_rial": round(max_loss),
        "max_profit_rial": None if max_profit_unlimited else round(max_profit),
        "max_profit_unlimited": max_profit_unlimited,
        "breakeven_spots_rial": sorted({round(x, 2) for x in roots}),
        "entry_cashflow_rial": round(sum(((-1 if x["action"] == "buy" else 1) * x["entry_price"] * x["contracts"] * x["contract_size"]) for x in clean)),
        "fee_assumption_rial_per_contract_per_leg": fee_per_contract,
        "legs": clean,
        "expiry_payoff_points": [{"underlying_rial": int(s), "pnl_rial": round(v)} for s, v in values],
    }


def _lognormal_cdf(spot: float, terminal: float, years: float, annual_drift: float, annual_vol: float) -> float:
    if terminal <= 0: return 0.0
    if years <= 0 or annual_vol <= 0: return 1.0 if terminal >= spot else 0.0
    z = (math.log(terminal / spot) - (annual_drift - 0.5 * annual_vol**2) * years) / (annual_vol * math.sqrt(years))
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def estimate_physical_probability_of_profit(
    legs: list[dict], *, spot: float, days_to_expiry: int,
    annual_drift: float, annual_volatility: float,
    fee_per_contract: float = 0.0,
) -> dict[str, Any]:
    """Model-based terminal win probability under a physical lognormal assumption.

    This is explicitly UNCALIBRATED until an out-of-sample validation process
    supplies a Wilson lower bound. It is not a Black-Scholes risk-neutral probability.
    """
    if spot <= 0 or days_to_expiry < 0 or annual_volatility <= 0:
        raise ValueError("invalid underlying or horizon inputs")
    years = max(days_to_expiry, 0.01) / 365.0
    payoff = evaluate_defined_risk_strategy(legs, fee_per_contract=fee_per_contract)
    if not payoff.get("defined_risk"):
        raise ValueError("probability is not computed for a strategy with unbounded loss")
    # Include both strike kinks AND exact breakeven roots. Omitting roots would
    # incorrectly classify an entire strike interval as profitable.
    boundaries = sorted({0.0, *(float(x["strike"]) for x in legs),
                         *(float(x) for x in payoff["breakeven_spots_rial"])})
    boundaries.append(math.inf)
    probability = 0.0
    for left, right in zip(boundaries, boundaries[1:]):
        probe = max(spot, left + max(spot, 1.0)) if math.isinf(right) else (left + right) / 2.0
        if _profit_at(legs, probe, fee_per_contract) <= 0: continue
        lo = _lognormal_cdf(spot, left, years, annual_drift, annual_volatility)
        hi = 1.0 if math.isinf(right) else _lognormal_cdf(spot, right, years, annual_drift, annual_volatility)
        probability += max(0.0, hi - lo)
    return {
        "probability_profit_pct": round(min(1.0, max(0.0, probability)) * 100, 2),
        "probability_basis": "physical_lognormal_terminal_scenario_estimate",
        "calibration_status": "unvalidated",
        "annual_drift_assumption": annual_drift,
        "annual_volatility_assumption": annual_volatility,
        "days_to_expiry": days_to_expiry,
    }


def wilson_lower_bound(wins: int, observations: int, z: float = 1.96) -> float | None:
    if observations <= 0 or wins < 0 or wins > observations: return None
    p = wins / observations
    denom = 1 + z*z/observations
    center = p + z*z/(2*observations)
    margin = z * math.sqrt((p*(1-p) + z*z/(4*observations))/observations)
    return max(0.0, (center - margin) / denom)


def passes_probability_gate(*, wins: int, observations: int, minimum_lower_bound: float = 0.80,
                            minimum_observations: int = 200) -> bool:
    lower = wilson_lower_bound(wins, observations)
    return bool(observations >= minimum_observations and lower is not None and lower >= minimum_lower_bound)
