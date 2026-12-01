"""Supplementary market, multi-timeframe, volume-profile and risk analytics.

These outputs are diagnostics until their incremental predictive value is validated
with out-of-sample walk-forward tests. No benchmark or sector proxy is guessed.
"""
from __future__ import annotations

import math
import numpy as np
import pandas as pd


def _valid_ohlcv(history: pd.DataFrame) -> pd.DataFrame:
    required = {"date", "open", "high", "low", "close", "volume"}
    if history is None or history.empty or not required.issubset(history.columns):
        return pd.DataFrame(columns=sorted(required))
    data = history.copy()
    for col in required:
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=list(required))
    data = data[(data["date"] > 0) & (data["open"] > 0) &
                (data["high"] > 0) & (data["low"] > 0) &
                (data["close"] > 0) & (data["volume"] > 0)]
    data = data[(data["high"] >= data["low"]) &
                data["open"].between(data["low"], data["high"]) &
                data["close"].between(data["low"], data["high"])]
    # prepare_valid_history() already supplies ascending, de-duplicated dates.
    # Preserve that fast path instead of invoking pandas/numpy argsort for every
    # diagnostic (the scanner calls this from concurrent symbol workers).
    data = data.drop_duplicates("date", keep="last")
    if not data["date"].is_monotonic_increasing:
        data = data.sort_values("date", kind="mergesort")
    return data.reset_index(drop=True)


def multi_timeframe_trend(history: pd.DataFrame) -> dict:
    """Resample daily OHLCV to completed weekly/monthly bars; no future bars."""
    data = _valid_ohlcv(history)
    if data.empty:
        return {"status": "insufficient_data", "weekly": None, "monthly": None}
    dates = pd.to_datetime(data["date"].astype("Int64").astype(str), format="%Y%m%d", errors="coerce")
    data = data.assign(_date=dates).dropna(subset=["_date"]).set_index("_date")
    result = {}
    for label, rule, minimum in (("weekly", "W-WED", 20), ("monthly", pd.offsets.MonthEnd(), 12)):
        bars = data.resample(rule).agg(
            open=("open", "first"), high=("high", "max"), low=("low", "min"),
            close=("close", "last"), volume=("volume", "sum")
        ).dropna(subset=["open", "high", "low", "close"])
        # Do not use the still-forming current week/month as a completed bar.
        if not bars.empty and data.index.max() < bars.index[-1]:
            bars = bars.iloc[:-1]
        if len(bars) < minimum:
            result[label] = {"status": "insufficient_data", "bars": int(len(bars))}
            continue
        close = bars["close"]
        fast = close.rolling(10).mean()
        slow = close.rolling(20).mean()
        last = float(close.iloc[-1])
        f, s = fast.iloc[-1], slow.iloc[-1]
        if pd.isna(f) or pd.isna(s):
            trend = "unknown"
        elif last > f > s:
            trend = "bullish"
        elif last < f < s:
            trend = "bearish"
        else:
            trend = "mixed"
        result[label] = {
            "status": "ok", "bars": int(len(bars)), "trend": trend,
            "close": last, "sma10": float(f), "sma20": float(s),
        }
    result["status"] = "ok" if any(v.get("status") == "ok" for k, v in result.items() if k != "status") else "insufficient_data"
    return result


def volume_profile(history: pd.DataFrame, bins: int = 40, value_area: float = 0.70) -> dict:
    """Approximate volume-at-price using typical price per daily bar.

    This is not tick-level/transaction-level Volume Profile; it is explicitly
    labelled an OHLCV approximation.
    """
    data = _valid_ohlcv(history)
    if bins < 5 or not 0 < value_area <= 1:
        raise ValueError("bins must be >=5 and value_area must be in (0, 1]")
    if data.empty:
        return {"status": "insufficient_data", "method": "daily_typical_price_weighted"}
    typical = (data["high"] + data["low"] + data["close"]) / 3
    lo, hi = float(typical.min()), float(typical.max())
    if not math.isfinite(lo + hi) or hi <= lo:
        return {"status": "insufficient_price_range", "method": "daily_typical_price_weighted"}
    edges = np.linspace(lo, hi, bins + 1)
    weights, _ = np.histogram(typical, bins=edges, weights=data["volume"])
    poc = int(np.argmax(weights))
    left = right = poc
    total = float(weights.sum())
    accumulated = float(weights[poc])
    while accumulated < total * value_area and (left > 0 or right < bins - 1):
        lv = float(weights[left - 1]) if left > 0 else -1
        rv = float(weights[right + 1]) if right < bins - 1 else -1
        if rv > lv:
            right += 1
            accumulated += max(rv, 0)
        else:
            left -= 1
            accumulated += max(lv, 0)
    return {
        "status": "ok", "method": "daily_typical_price_weighted_approximation",
        "poc": float((edges[poc] + edges[poc + 1]) / 2),
        "value_area_low": float(edges[left]),
        "value_area_high": float(edges[right + 1]),
        "bins": int(bins), "value_area_pct": float(value_area),
    }


def relative_strength(history: pd.DataFrame, benchmark: pd.DataFrame | None, windows=(20, 60)) -> dict:
    """Compare same-date stock and benchmark returns; requires explicit benchmark data."""
    stock = _valid_ohlcv(history)
    if benchmark is None:
        return {"status": "benchmark_unavailable", "windows": {}}
    market = benchmark.copy() if isinstance(benchmark, pd.DataFrame) else pd.DataFrame()
    if not market.empty and {"date", "close"}.issubset(market.columns):
        market["date"] = pd.to_numeric(market["date"], errors="coerce")
        market["close"] = pd.to_numeric(market["close"], errors="coerce")
        market = market.dropna(subset=["date", "close"])
        market = market[(market["date"] > 0) & (market["close"] > 0)]
        market = market.drop_duplicates("date", keep="last").sort_values("date")
    else:
        market = pd.DataFrame()
    if stock.empty or market.empty:
        return {"status": "insufficient_data", "windows": {}}
    joined = stock[["date", "close"]].merge(
        market[["date", "close"]], on="date", suffixes=("_stock", "_benchmark")
    ).sort_values("date")
    output = {}
    for window in windows:
        if len(joined) <= int(window):
            output[str(window)] = None
            continue
        sret = joined["close_stock"].iloc[-1] / joined["close_stock"].iloc[-1-int(window)] - 1
        bret = joined["close_benchmark"].iloc[-1] / joined["close_benchmark"].iloc[-1-int(window)] - 1
        output[str(window)] = {
            "stock_return_pct": round(float(sret * 100), 3),
            "benchmark_return_pct": round(float(bret * 100), 3),
            "excess_return_pct": round(float((sret - bret) * 100), 3),
        }
    return {"status": "ok", "windows": output}


def market_breadth(snapshot: pd.DataFrame, sector_column: str = "csv") -> dict:
    """Snapshot breadth from explicit last/previous close fields; excludes invalid rows."""
    if snapshot is None or snapshot.empty or not {"close", "previous_close"}.issubset(snapshot.columns):
        return {"status": "unavailable"}
    close = pd.to_numeric(snapshot["close"], errors="coerce")
    previous = pd.to_numeric(snapshot["previous_close"], errors="coerce")
    valid = close.notna() & previous.notna() & (close > 0) & (previous > 0)
    delta = close[valid] - previous[valid]
    advances, declines, unchanged = int((delta > 0).sum()), int((delta < 0).sum()), int((delta == 0).sum())
    total = advances + declines + unchanged
    result = {
        "status": "ok", "valid_instruments": total,
        "advancers": advances, "decliners": declines, "unchanged": unchanged,
        "advance_decline_ratio": round(advances / declines, 3) if declines else None,
        "advance_pct": round(100 * advances / total, 2) if total else None,
    }
    if sector_column in snapshot.columns:
        sectors = {}
        sector_values = snapshot.loc[valid, sector_column].astype(str).str.strip()
        for code in sorted(set(sector_values) - {"", "nan", "None"}):
            mask = sector_values == code
            changes = delta.loc[mask]
            up, down, flat = int((changes > 0).sum()), int((changes < 0).sum()), int((changes == 0).sum())
            count = up + down + flat
            sectors[code] = {
                "instruments": count, "advancers": up, "decliners": down,
                "unchanged": flat,
                "advance_pct": round(100 * up / count, 2) if count else None,
            }
        result["sector_breadth"] = sectors
    return result


def classify_market_regime(breadth: dict, benchmarks: dict | None = None) -> dict:
    """Conservative market regime label from market breadth and observed index returns."""
    if not isinstance(breadth, dict) or breadth.get("status") != "ok":
        return {"status": "unavailable", "label": "unknown", "reason": "Market breadth unavailable."}
    advance = breadth.get("advance_pct")
    try:
        advance = float(advance)
    except (TypeError, ValueError):
        return {"status": "unavailable", "label": "unknown", "reason": "Advance percentage unavailable."}
    benchmark_rows = [v for v in (benchmarks or {}).values() if isinstance(v, dict) and v.get("status") == "available"]
    positive = sum(1 for v in benchmark_rows if float(v.get("return_20d_pct", 0) or 0) > 0)
    negative = sum(1 for v in benchmark_rows if float(v.get("return_20d_pct", 0) or 0) < 0)
    if advance >= 60 and positive >= 1:
        label = "bullish"
    elif advance <= 40 and negative >= 1:
        label = "bearish"
    else:
        label = "mixed"
    return {
        "status": "ok", "label": label,
        "advance_pct": round(advance, 2),
        "benchmark_positive_20d": positive,
        "benchmark_negative_20d": negative,
        "benchmarks_available": len(benchmark_rows),
        "method": "snapshot_breadth_plus_observed_20d_index_returns",
        "note": "Regime is a conservative screening filter, not a market forecast.",
    }


def risk_diagnostics(history: pd.DataFrame) -> dict:
    """Historical volatility, drawdown and ATR/price diagnostics."""
    data = _valid_ohlcv(history)
    if len(data) < 22:
        return {"status": "insufficient_data"}
    close = data["close"].astype(float)
    returns = close.pct_change().dropna()
    volatility = float(returns.tail(60).std(ddof=1) * math.sqrt(252) * 100)
    drawdown = close / close.cummax() - 1
    tr = pd.concat([
        data["high"] - data["low"],
        (data["high"] - close.shift()).abs(),
        (data["low"] - close.shift()).abs(),
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/14, adjust=False, min_periods=14).mean().iloc[-1]
    last = float(close.iloc[-1])
    return {
        "status": "ok",
        "annualized_volatility_pct": round(volatility, 2),
        "max_drawdown_60d_pct": round(float(drawdown.tail(60).min() * 100), 2),
        "atr14_pct": round(float(atr / last * 100), 2) if pd.notna(atr) else None,
    }
