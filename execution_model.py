"""Conservative liquidity participation audit for daily-OHLC backtests."""
from __future__ import annotations

import math
import pandas as pd


def apply_liquidity_execution_audit(
    trade: dict,
    history: pd.DataFrame,
    *,
    max_daily_participation: float = 0.01,
    position_adv_fraction: float = 0.01,
) -> dict:
    """Re-estimate staged fills under a normalized position/volume constraint.

    The reference position equals 1% of the 20-session ADV before entry.
    Each exit day permits fills up to 1% of that day's reported volume.
    Unfilled portions are not carried forward and receive zero credited P&L;
    this is deliberately conservative and does not model queue priority.
    """
    if not (0 < max_daily_participation <= 1):
        raise ValueError("max_daily_participation must be in (0, 1]")
    if not (0 < position_adv_fraction <= 1):
        raise ValueError("position_adv_fraction must be in (0, 1]")
    required = {"date", "volume"}
    if history is None or history.empty or not required.issubset(history.columns):
        return {"liquidity_status": "missing_history_or_volume"}
    data = history.copy()
    data["date"] = pd.to_numeric(data["date"], errors="coerce")
    data["volume"] = pd.to_numeric(data["volume"], errors="coerce")
    entry_date = pd.to_numeric(pd.Series([trade.get("entry_date")]), errors="coerce").iloc[0]
    matches = data.index[data["date"].eq(entry_date)].tolist()
    if not matches:
        return {"liquidity_status": "entry_date_not_found"}
    entry_index = matches[-1]
    prior = data.iloc[max(0, entry_index - 20):entry_index]["volume"]
    prior = prior[prior.notna() & prior.gt(0)]
    if len(prior) < 5:
        return {"liquidity_status": "insufficient_20d_adv"}
    adv = float(prior.mean())
    position_shares = adv * position_adv_fraction
    if not math.isfinite(position_shares) or position_shares <= 0:
        return {"liquidity_status": "invalid_position_size"}

    direction = str(trade.get("direction", "bullish"))
    sign = 1 if direction == "bullish" else -1
    entry_price = float(trade.get("entry_open") or 0)
    if entry_price <= 0:
        return {"liquidity_status": "invalid_entry_price"}
    fills = trade.get("staged_fills") or []
    filled_weight = 0.0
    adjusted_return = 0.0
    capacity_by_date = {}
    daily_capacity_shares_by_date = {}
    adjusted_fills = []
    for fill in fills:
        date = int(fill.get("date"))
        if date not in capacity_by_date:
            rows = data.index[data["date"].eq(date)].tolist()
            if not rows:
                daily_capacity_shares_by_date[date] = 0.0
            else:
                daily_volume = float(data.loc[rows[-1], "volume"] or 0)
                daily_capacity_shares_by_date[date] = max(
                    0.0, daily_volume * max_daily_participation
                )
            capacity_by_date[date] = (
                daily_capacity_shares_by_date[date] / position_shares
            )
        daily_capacity_shares = daily_capacity_shares_by_date[date]
        available_weight = capacity_by_date[date]
        planned_weight = max(0.0, float(fill.get("weight", 0)))
        actual_weight = min(planned_weight, available_weight)
        capacity_by_date[date] = max(0.0, available_weight - actual_weight)
        price = float(fill.get("price") or 0)
        if price > 0 and actual_weight > 0:
            adjusted_return += actual_weight * sign * (price / entry_price - 1.0) * 100
            filled_weight += actual_weight
        adjusted_fills.append({
            "date": date,
            "kind": str(fill.get("kind") or "staged_exit"),
            "planned_weight": round(planned_weight, 8),
            "filled_weight": round(actual_weight if price > 0 else 0.0, 8),
            "daily_capacity_shares": round(daily_capacity_shares, 8),
            "price": price if price > 0 else None,
        })
    return {
        "liquidity_status": "audited",
        "liquidity_adv_shares_20d": round(adv, 2),
        "liquidity_reference_position_shares": round(position_shares, 2),
        "liquidity_max_daily_participation_pct": round(max_daily_participation * 100, 4),
        "liquidity_position_pct_adv": round(position_adv_fraction * 100, 4),
        "liquidity_fill_ratio_pct": round(min(100.0, filled_weight * 100), 4),
        "liquidity_unfilled_weight_pct": round(max(0.0, 100.0 - filled_weight * 100), 4),
        "liquidity_adjusted_staged_fills": adjusted_fills,
        "liquidity_adjusted_gross_return_pct": round(adjusted_return, 4),
        "liquidity_assumption": "reference position 1% of prior 20-session ADV; daily fill cap 1% of session volume; unfilled quantity receives zero credited P&L",
    }
