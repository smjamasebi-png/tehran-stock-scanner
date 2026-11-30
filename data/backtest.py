"""Leakage-aware walk-forward backtest for confirmed technical signals.

Signals are evaluated on each historical prefix only. Entries occur at the
next session open; exits use the close after 5/10/20 holding sessions.
This is research output, not a trading recommendation.
"""
from __future__ import annotations

import math
from collections import defaultdict

import pandas as pd

from data.divergence import analyze_divergences
from data.fibonacci import analyze_fibonacci
from data.indicators import calculate_indicators
from data.price_action import analyze_price_action
from data.price_patterns import analyze_price_patterns, _pivots


DEFAULT_HORIZONS = (5, 10, 20)
DEFAULT_MIN_HISTORY = 60


def _valid_price(value) -> bool:
    try:
        number = float(value)
        return math.isfinite(number) and number > 0
    except (TypeError, ValueError):
        return False


def _signal_key(signal: dict, signal_index: int) -> tuple:
    pivots = tuple(signal.get("pivot_indices") or ())
    if signal.get("pivot_1") and signal.get("pivot_2"):
        pivots = (
            signal["pivot_1"].get("index"),
            signal["pivot_2"].get("index"),
        )
    anchors = signal.get("anchors") or {}
    if anchors:
        pivots = (
            anchors.get("start_index"),
            anchors.get("end_index"),
            anchors.get("pullback_index"),
        )
    # Candle patterns have no swing anchors and are valid independent daily events.
    if not any(value is not None for value in pivots):
        pivots = (signal_index,)
    return (
        signal.get("source"),
        signal.get("name"),
        signal.get("direction"),
        signal.get("oscillator"),
        pivots,
    )


def _collect_confirmed_signals(prefix: pd.DataFrame, indicators: pd.DataFrame,
                               signal_index: int) -> list[dict]:
    found = []
    patterns = analyze_price_patterns(prefix)
    for group_name, accepted in (
        ("classical", {"confirmed"}),
        ("elliott", {"confirmed_candidate"}),
    ):
        for item in patterns.get(group_name, []):
            if item.get("status") in accepted and item.get("direction") in {"bullish", "bearish"}:
                found.append({
                    **item, "source": group_name,
                    "pivot_indices": item.get("pivot_indices", []),
                })

    pa = analyze_price_action(prefix)
    for item in pa.get("candles", []) + pa.get("setups", []):
        if item.get("status") == "confirmed" and item.get("direction") in {"bullish", "bearish"}:
            found.append({**item, "source": "price_action"})
    for item in pa.get("market_structure", {}).get("events", []):
        name = item.get("name", "")
        direction = "bullish" if name.startswith("bullish") else "bearish" if name.startswith("bearish") else None
        if item.get("status") == "confirmed" and direction:
            found.append({
                **item, "name": name, "direction": direction,
                "source": "price_action", "pivot_indices": [],
            })

    divergence = analyze_divergences(prefix, indicators)
    for item in divergence.get("signals", []):
        if item.get("status") == "confirmed":
            found.append({**item, "source": "divergence"})

    fib = analyze_fibonacci(prefix)
    if fib.get("status") == "analyzed" and fib.get("confluence") and fib.get("direction") in {"bullish", "bearish"}:
        found.append({
            "name": "fibonacci_retracement_confluence",
            "direction": fib["direction"],
            "status": "confirmed",
            "source": "fibonacci",
            "anchors": fib.get("anchors") or {},
            "pivot_indices": [
                value for value in (
                    (fib.get("anchors") or {}).get("start_index"),
                    (fib.get("anchors") or {}).get("end_index"),
                    (fib.get("anchors") or {}).get("pullback_index"),
                ) if value is not None
            ],
            "confluence": fib.get("confluence"),
        })
    # Deduplicate multiple detector paths for the same pattern on the same prefix.
    unique = {}
    for item in found:
        key = _signal_key(item, signal_index)
        unique[key] = item
    return list(unique.values())


def _aggregate(trades: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for trade in trades:
        groups[(trade["instrument_type"], trade["source"], trade["pattern"],
                trade["direction"], trade["horizon_sessions"])].append(trade)
    summary = []
    for key, rows in sorted(groups.items()):
        returns = [row["net_return_pct"] for row in rows]
        gross = [row["gross_return_pct"] for row in rows]
        wins = [value for value in returns if value > 0]
        losses = [value for value in returns if value < 0]
        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        summary.append({
            "instrument_type": key[0],
            "source": key[1],
            "pattern": key[2],
            "direction": key[3],
            "horizon_sessions": key[4],
            "trade_count": len(rows),
            "win_rate_pct": round(100 * len(wins) / len(rows), 2),
            "average_gross_return_pct": round(sum(gross) / len(gross), 4),
            "median_gross_return_pct": round(float(pd.Series(gross).median()), 4),
            "average_net_return_pct": round(sum(returns) / len(returns), 4),
            "median_net_return_pct": round(float(pd.Series(returns).median()), 4),
            "profit_factor": round(gross_profit / gross_loss, 4) if gross_loss > 0 else (None if not wins else "inf"),
        })
    return summary


def run_walk_forward_backtest(history: pd.DataFrame, instrument_type: str = "stock",
                              round_trip_cost_bps: float = 0.0,
                              horizons=DEFAULT_HORIZONS,
                              min_history: int = DEFAULT_MIN_HISTORY,
                              window: int = 3) -> dict:
    """Backtest confirmed signals without looking beyond each signal date.

    instrument_type is explicitly stock or fund so results cannot be mixed.
    round_trip_cost_bps is deducted from each trade return (e.g. 100 = 1%).
    """
    if instrument_type not in {"stock", "fund"}:
        raise ValueError("instrument_type must be 'stock' or 'fund'")
    if not math.isfinite(float(round_trip_cost_bps)) or round_trip_cost_bps < 0:
        raise ValueError("round_trip_cost_bps must be a finite non-negative number")
    horizons = tuple(sorted(set(int(value) for value in horizons)))
    if not horizons or any(value <= 0 for value in horizons):
        raise ValueError("horizons must contain positive session counts")
    required = {"date", "open", "high", "low", "close", "volume"}
    if history is None or history.empty or not required.issubset(history.columns):
        return {"status": "missing_history_or_columns", "trades": [], "summary": [],
                "audit": {"input_rows": 0 if history is None else len(history)}}

    data = history.copy().reset_index(drop=True)
    for column in required:
        data[column] = pd.to_numeric(data[column], errors="coerce")

    # Preserve counts from the raw response before deduplication. A duplicate
    # date is a data-quality issue and must not disappear silently in the audit.
    raw_input_rows = len(data)
    valid_dates = data["date"].notna() & (data["date"] > 0)
    duplicate_date_rows = int(
        data.loc[valid_dates, "date"].duplicated(keep="last").sum()
    )
    data = data.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)

    prices = data[["open", "high", "low", "close"]]
    price_missing_or_nonpositive = (
        prices.isna().any(axis=1) | prices.le(0).any(axis=1)
    )
    volume_missing_or_negative = data["volume"].isna() | data["volume"].lt(0)
    zero_volume = data["volume"].eq(0)
    high_below_low = data["high"].lt(data["low"])
    open_outside_range = ~data["open"].between(data["low"], data["high"])
    close_outside_range = ~data["close"].between(data["low"], data["high"])

    # A zero-volume session cannot provide an executable next-session signal
    # bar. Keep it in the audit, but exclude it from indicator and trade logic.
    valid = (
        valid_dates.loc[data.index] if False else
        data["date"].notna() & (data["date"] > 0)
    )
    valid &= ~price_missing_or_nonpositive
    valid &= ~volume_missing_or_negative & ~zero_volume
    valid &= ~high_below_low & ~open_outside_range & ~close_outside_range

    excluded_rows = int((~valid).sum())
    audit_quality = {
        "raw_input_rows": raw_input_rows,
        "rows_after_date_deduplication": len(data),
        "duplicate_date_rows_removed": duplicate_date_rows,
        "invalid_date_rows": int((data["date"].isna() | data["date"].le(0)).sum()),
        "missing_or_nonpositive_ohlc_rows": int(price_missing_or_nonpositive.sum()),
        "missing_or_negative_volume_rows": int(volume_missing_or_negative.sum()),
        "zero_volume_non_trading_rows": int(zero_volume.sum()),
        "high_below_low_rows": int(high_below_low.sum()),
        "open_outside_high_low_rows": int(open_outside_range.sum()),
        "close_outside_high_low_rows": int(close_outside_range.sum()),
        "excluded_rows_union": excluded_rows,
    }
    data = data.loc[valid].reset_index(drop=True)
    if len(data) < min_history + 1:
        return {"status": "insufficient_history", "trades": [], "summary": [],
                "audit": {"input_rows": raw_input_rows, "usable_rows": len(data),
                          "excluded_invalid_rows": excluded_rows,
                          "quality": audit_quality,
                          "min_history": min_history}}

    trades = []
    not_matured = 0
    invalid_forward_prices = 0
    seen = set()
    for signal_idx in range(min_history - 1, len(data) - 1):
        prefix = data.iloc[:signal_idx + 1].copy().reset_index(drop=True)
        try:
            indicators = calculate_indicators(prefix)
            signals = _collect_confirmed_signals(prefix, indicators, signal_idx)
        except (ValueError, KeyError, IndexError, TypeError):
            continue
        entry_idx = signal_idx + 1
        for signal in signals:
            identity = _signal_key(signal, signal_idx)
            # One entry per pattern/pivot set, at the first date it is confirmed.
            if identity in seen:
                continue
            seen.add(identity)
            direction = signal["direction"]
            sign = 1 if direction == "bullish" else -1
            entry_open = data.iloc[entry_idx]["open"]
            if not _valid_price(entry_open):
                invalid_forward_prices += len(horizons)
                continue
            for horizon in horizons:
                exit_idx = entry_idx + horizon - 1
                if exit_idx >= len(data):
                    not_matured += 1
                    continue
                exit_close = data.iloc[exit_idx]["close"]
                if not _valid_price(exit_close):
                    invalid_forward_prices += 1
                    continue
                gross = sign * (float(exit_close) / float(entry_open) - 1) * 100
                net = gross - float(round_trip_cost_bps) / 100
                trades.append({
                    "instrument_type": instrument_type,
                    "source": signal.get("source"),
                    "pattern": signal.get("name"),
                    "direction": direction,
                    "signal_date": int(data.iloc[signal_idx]["date"]),
                    "entry_date": int(data.iloc[entry_idx]["date"]),
                    "entry_open": float(entry_open),
                    "exit_date": int(data.iloc[exit_idx]["date"]),
                    "exit_close": float(exit_close),
                    "horizon_sessions": horizon,
                    "gross_return_pct": round(gross, 4),
                    "round_trip_cost_bps": float(round_trip_cost_bps),
                    "net_return_pct": round(net, 4),
                    "signal_confidence": signal.get("confidence"),
                    "signal_details": signal,
                })

    return {
        "status": "completed",
        "trades": trades,
        "summary": _aggregate(trades),
        "audit": {
            "input_rows": raw_input_rows,
            "usable_rows": len(data),
            "excluded_invalid_rows": excluded_rows,
            "quality": audit_quality,
            "signals_with_insufficient_forward_horizon": not_matured,
            "invalid_forward_prices": invalid_forward_prices,
            "instrument_type": instrument_type,
            "round_trip_cost_bps": float(round_trip_cost_bps),
            "horizons": list(horizons),
            "lookahead_policy": "prefix-only detection; next-session open entry; close exit after N sessions",
            "data_quality_caveat": "Historical daily OHLC may be revised after canceled trades; block trades are not merged here; corporate-action adjustment status must be verified before interpreting returns.",
        },
    }
