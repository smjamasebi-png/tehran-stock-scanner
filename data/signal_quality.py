"""Experimental, non-scoring signal-quality diagnostics.

All calculations use information available at the signal date. The daily OHLCV
VCP proxy is explicitly approximate; investor-flow persistence is unavailable
unless a historical, cancellation-audited series is supplied.
"""
from __future__ import annotations

import math
import numpy as np
import pandas as pd


def _clean(history: pd.DataFrame) -> pd.DataFrame:
    required = {"date", "high", "low", "close", "volume"}
    if history is None or history.empty or not required.issubset(history.columns):
        return pd.DataFrame(columns=sorted(required))
    data = history.copy()
    for col in required:
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=list(required))
    data = data[(data["date"] > 0) & (data["high"] >= data["low"])
                & (data["low"] > 0) & (data["close"] > 0) & (data["volume"] >= 0)]
    data = data.drop_duplicates("date", keep="last").sort_values("date", kind="mergesort")
    return data.reset_index(drop=True)


def efficiency_ratio(close: pd.Series, period: int = 20) -> float | None:
    values = pd.to_numeric(close, errors="coerce").dropna()
    if period < 2 or len(values) < period + 1:
        return None
    window = values.iloc[-period-1:]
    net = abs(float(window.iloc[-1] - window.iloc[0]))
    path = float(window.diff().abs().sum())
    return round(net / path, 4) if path > 0 else 0.0


def choppiness_index(history: pd.DataFrame, period: int = 14) -> float | None:
    data = _clean(history)
    if period < 2 or len(data) < period + 1:
        return None
    h, l, c = data["high"], data["low"], data["close"]
    prev = c.shift(1)
    tr = pd.concat([h-l, (h-prev).abs(), (l-prev).abs()], axis=1).max(axis=1)
    total_tr = float(tr.iloc[-period:].sum())
    highest = float(h.iloc[-period:].max())
    lowest = float(l.iloc[-period:].min())
    span = highest - lowest
    if total_tr <= 0 or span <= 0:
        return None
    return round(100 * math.log10(total_tr / span) / math.log10(period), 2)


def relative_strength_matrix(history: pd.DataFrame, benchmarks: dict | None = None,
                             windows=(20, 60, 120)) -> dict:
    stock = _clean(history)
    result = {}
    if stock.empty:
        return {"status": "insufficient_data", "benchmarks": result}
    for name, raw in (benchmarks or {}).items():
        # Index histories are intentionally stored as date/close only because
        # index volume can be zero or unavailable. Do not apply the stock OHLCV
        # validator to benchmark inputs.
        if raw is None or raw.empty or not {"date", "close"}.issubset(raw.columns):
            result[name] = {str(window): None for window in windows}
            continue
        market = raw[["date", "close"]].copy()
        market["date"] = pd.to_numeric(market["date"], errors="coerce")
        market["close"] = pd.to_numeric(market["close"], errors="coerce")
        market = market.dropna(subset=["date", "close"])
        market = market[(market["date"] > 0) & (market["close"] > 0)]
        market = market.drop_duplicates("date", keep="last").sort_values("date")
        joined = stock[["date", "close"]].merge(
            market[["date", "close"]], on="date", suffixes=("_stock", "_benchmark")
        ).sort_values("date")
        metrics = {}
        for window in windows:
            if len(joined) <= int(window):
                metrics[str(window)] = None
                continue
            sr = joined["close_stock"].iloc[-1] / joined["close_stock"].iloc[-1-window] - 1
            br = joined["close_benchmark"].iloc[-1] / joined["close_benchmark"].iloc[-1-window] - 1
            metrics[str(window)] = round(float((sr-br)*100), 3)
        result[name] = metrics
    return {"status": "ok" if result else "benchmark_unavailable",
            "excess_return_pct": result,
            "note": "Same-date excess return versus explicit benchmark; not sector-peer rank."}


def vcp_breakout_diagnostic(history: pd.DataFrame) -> dict:
    """Conservative daily-bar contraction/breakout proxy, not a full pivot VCP."""
    data = _clean(history)
    if len(data) < 45:
        return {"status": "insufficient_data", "method": "daily_range_contraction_proxy"}
    tr = pd.concat([
        data["high"] - data["low"],
        (data["high"] - data["close"].shift()).abs(),
        (data["low"] - data["close"].shift()).abs(),
    ], axis=1).max(axis=1)
    recent = float(tr.iloc[-5:].mean())
    prior = float(tr.iloc[-25:-5].mean())
    vol_base = float(data["volume"].iloc[-25:-5].mean())
    vol_recent = float(data["volume"].iloc[-5:].mean())
    resistance = float(data["high"].iloc[-21:-1].max())
    close = float(data["close"].iloc[-1])
    rel_vol = float(data["volume"].iloc[-1] / data["volume"].iloc[-20:].mean()) if data["volume"].iloc[-20:].mean() > 0 else None
    contraction = recent < prior * 0.80 if prior > 0 else False
    volume_dryup = vol_recent < vol_base * 0.80 if vol_base > 0 else False
    breakout = close > resistance
    confirmed = bool(breakout and rel_vol is not None and rel_vol >= 1.5)
    return {
        "status": "ok", "method": "daily_range_contraction_proxy",
        "range_contraction_ratio": round(recent/prior, 4) if prior > 0 else None,
        "volume_contraction_ratio": round(vol_recent/vol_base, 4) if vol_base > 0 else None,
        "resistance_reference": resistance, "relative_volume_latest": round(rel_vol, 3) if rel_vol is not None else None,
        "contraction_detected": bool(contraction), "volume_dryup_detected": bool(volume_dryup),
        "close_breakout": bool(breakout), "breakout_with_volume": confirmed,
        "label": "contraction_and_volume_confirmed_breakout" if contraction and volume_dryup and confirmed
                 else "contraction_watch" if contraction and volume_dryup
                 else "no_confirmed_vcp_proxy",
        "caveat": "Daily OHLCV proxy; not a full pivot-by-pivot VCP pattern."
    }


def flow_persistence_diagnostic(historical_flow: pd.DataFrame | None = None) -> dict:
    """Require historical audited flow; never extrapolate a one-day snapshot."""
    if historical_flow is None or historical_flow.empty:
        return {"status": "unavailable",
                "reason": "Only a single-day investor snapshot is available; multi-session persistence cannot be verified."}
    required = {"date", "net_flow", "audit_status"}
    if not required.issubset(historical_flow.columns):
        return {"status": "incomplete", "reason": "Historical flow lacks date/net_flow/audit_status fields."}
    data = historical_flow.copy()
    data["net_flow"] = pd.to_numeric(data["net_flow"], errors="coerce")
    data = data[data["audit_status"].astype(str).str.lower().eq("verified")].dropna(subset=["net_flow"])
    data = data.sort_values("date").tail(5)
    if len(data) < 5:
        return {"status": "insufficient_verified_sessions", "verified_sessions": int(len(data))}
    positive = int((data["net_flow"] > 0).sum())
    return {"status": "ok", "verified_sessions": 5, "positive_sessions": positive,
            "persistent_positive_flow": positive >= 4,
            "net_flow_sum": float(data["net_flow"].sum()),
            "method": "five_session_cancellation_audited_net_flow"}


def evaluate_walk_forward(history: pd.DataFrame, forward_sessions=(5, 20),
                          transaction_cost_pct: float = 1.0) -> dict:
    """Descriptive event study: signal at close t, returns start at t+1.

    Experimental VCP proxy only. Costs are a transparent user-configurable
    round-trip haircut, not a broker-specific fee schedule.
    """
    data = _clean(history)
    if len(data) < 60:
        return {"status": "insufficient_data", "events": 0}
    tr = pd.concat([
        data["high"] - data["low"],
        (data["high"] - data["close"].shift()).abs(),
        (data["low"] - data["close"].shift()).abs(),
    ], axis=1).max(axis=1)
    records = []
    for i in range(45, len(data)-max(forward_sessions)):
        recent = float(tr.iloc[i-4:i+1].mean())
        prior = float(tr.iloc[i-24:i-4].mean())
        base_vol = float(data["volume"].iloc[i-24:i-4].mean())
        dry = base_vol > 0 and float(data["volume"].iloc[i-4:i+1].mean()) < base_vol * .8
        resistance = float(data["high"].iloc[i-20:i].max())
        rv_base = float(data["volume"].iloc[i-19:i+1].mean())
        breakout = float(data["close"].iloc[i]) > resistance and rv_base > 0 and float(data["volume"].iloc[i]) / rv_base >= 1.5
        if prior > 0 and recent < prior*.8 and dry and breakout:
            row = {"signal_date": int(data["date"].iloc[i])}
            for horizon in forward_sessions:
                ret = float(data["close"].iloc[i+horizon] / data["close"].iloc[i] - 1) * 100
                row[f"net_return_{horizon}d_pct"] = round(ret-transaction_cost_pct, 3)
            records.append(row)
    summary = {"status": "ok", "events": len(records),
               "transaction_cost_round_trip_pct": transaction_cost_pct,
               "method": "chronological_close_signal_next_session_entry",
               "warning": "Descriptive in-sample event study; not proof of predictive edge or a substitute for multi-year out-of-sample validation."}
    for horizon in forward_sessions:
        vals = [r[f"net_return_{horizon}d_pct"] for r in records]
        summary[f"horizon_{horizon}"] = {
            "mean_net_return_pct": round(float(np.mean(vals)), 3) if vals else None,
            "median_net_return_pct": round(float(np.median(vals)), 3) if vals else None,
            "positive_rate_pct": round(100*sum(v > 0 for v in vals)/len(vals), 2) if vals else None,
        }
    summary["sample_events"] = records[:100]
    return summary


def analyze_signal_quality(history: pd.DataFrame, benchmarks: dict | None = None,
                           historical_flow: pd.DataFrame | None = None) -> dict:
    data = _clean(history)
    if data.empty:
        return {"status": "insufficient_data"}
    er = efficiency_ratio(data["close"], 20)
    chop = choppiness_index(data, 14)
    vcp = vcp_breakout_diagnostic(data)
    rs = relative_strength_matrix(data, benchmarks)
    flow = flow_persistence_diagnostic(historical_flow)
    # Diagnostic only: deliberately no aggregate score or effect on buy eligibility.
    return {
        "status": "ok", "experimental_only": True, "affects_technical_score": False,
        "efficiency_ratio_20": er,
        "efficiency_interpretation": ("directional" if er is not None and er >= .40 else
                                      "choppy_or_inefficient" if er is not None else "unavailable"),
        "choppiness_index_14": chop,
        "choppiness_interpretation": ("trend_favorable" if chop is not None and chop < 38.2 else
                                      "range_or_choppy" if chop is not None and chop > 61.8 else
                                      "intermediate_or_unavailable"),
        "relative_strength": rs, "vcp_breakout": vcp,
        "flow_persistence": flow,
        "walk_forward_event_study": evaluate_walk_forward(data),
    }
