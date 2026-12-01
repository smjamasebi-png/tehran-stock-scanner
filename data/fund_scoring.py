"""Price/liquidity scorer for target funds from TSETMC Fund/GetFunds registry.

This is deliberately separate from the common-stock technical scorer.
NAV premium/discount is not included until a reliable NAV source is wired in.
All turnover values are in the source currency (normally rials).
"""
from __future__ import annotations

import math
import pandas as pd


MIN_HISTORY = 61


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def score_fund_history(history: pd.DataFrame) -> dict:
    """Score one fund's daily price history; expects ascending date order."""
    required = {"date", "close", "volume"}
    if history is None or history.empty or not required.issubset(history.columns):
        return {"ready": False, "score": None, "rating": "insufficient_data",
                "reason": "Missing daily history or required columns."}

    data = history.copy()
    for col in ("date", "close", "volume"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=["date", "close", "volume"])
    data = data[(data["close"] > 0) & (data["volume"] >= 0)]
    data = data.drop_duplicates(subset=["date"], keep="last").sort_values("date")
    if len(data) < MIN_HISTORY:
        return {"ready": False, "score": None, "rating": "insufficient_data",
                "history_records": int(len(data)),
                "reason": f"At least {MIN_HISTORY} valid sessions are required."}

    close = data["close"].astype(float)
    volume = data["volume"].astype(float)
    returns = close.pct_change().dropna()
    ret_20 = _finite(close.iloc[-1] / close.iloc[-21] - 1)
    ret_60 = _finite(close.iloc[-1] / close.iloc[-61] - 1)
    annual_vol = _finite(returns.tail(60).std(ddof=1) * math.sqrt(252))
    drawdown = close / close.cummax() - 1
    max_dd_60 = _finite(drawdown.tail(60).min())
    turnover = close * volume
    median_turnover_20 = _finite(turnover.tail(20).median())

    if any(v is None for v in (ret_20, ret_60, annual_vol, max_dd_60, median_turnover_20)):
        return {"ready": False, "score": None, "rating": "insufficient_data",
                "history_records": int(len(data)),
                "reason": "One or more required fund metrics could not be calculated."}

    # Transparent rule points. Turnover thresholds are rials/day.
    momentum_20 = 20 if ret_20 >= 0.10 else 15 if ret_20 >= 0.03 else 10 if ret_20 > 0 else 0
    momentum_60 = 20 if ret_60 >= 0.20 else 15 if ret_60 >= 0.08 else 10 if ret_60 > 0 else 0
    risk_points = 20 if annual_vol <= 0.25 else 15 if annual_vol <= 0.40 else 10 if annual_vol <= 0.60 else 5 if annual_vol <= 0.80 else 0
    drawdown_points = 20 if max_dd_60 >= -0.10 else 15 if max_dd_60 >= -0.20 else 10 if max_dd_60 >= -0.30 else 5 if max_dd_60 >= -0.45 else 0
    liquidity_points = 20 if median_turnover_20 >= 10_000_000_000 else 15 if median_turnover_20 >= 5_000_000_000 else 10 if median_turnover_20 >= 1_000_000_000 else 5 if median_turnover_20 >= 250_000_000 else 0
    score = momentum_20 + momentum_60 + risk_points + drawdown_points + liquidity_points
    rating = "strong" if score >= 75 else "watch" if score >= 55 else "weak"

    return {
        "ready": True,
        "score": int(score),
        "rating": rating,
        "history_records": int(len(data)),
        "return_20d_pct": round(ret_20 * 100, 2),
        "return_60d_pct": round(ret_60 * 100, 2),
        "annualized_volatility_pct": round(annual_vol * 100, 2),
        "max_drawdown_60d_pct": round(max_dd_60 * 100, 2),
        "median_turnover_20d": round(median_turnover_20, 2),
        "components": {
            "momentum_20d": momentum_20,
            "momentum_60d": momentum_60,
            "risk": risk_points,
            "drawdown": drawdown_points,
            "liquidity": liquidity_points,
        },
        "nav_status": "not_included_no_verified_nav_feed",
        "notes": [
            "Fund score is separate from common-stock technical ranking.",
            "NAV premium/discount is not scored because a verified NAV feed is not yet connected.",
            "Score is a screening metric, not a buy recommendation.",
        ],
    }
