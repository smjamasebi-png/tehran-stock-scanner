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
from data.advanced_analysis import multi_timeframe_trend, volume_profile, risk_diagnostics
from data.scoring import add_volume_average, score_latest_signal
from data.winner_feature_research import technical_feature_columns
from data.composite_scoring import calculate_composite_score


DEFAULT_HORIZONS = (5, 10, 20, 60, 120)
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



def simulate_staged_exit(
    history: pd.DataFrame,
    entry_index: int,
    direction: str,
    entry_price: float,
    risk_per_share: float,
    horizon_sessions: int,
    exit_weights=(0.40, 0.30, 0.30),
    reward_multiples=(2.0, 3.0, 4.0),
) -> dict:
    """Conservative OHLC simulation of 40/30/30 exits at 2R/3R/4R.

    If stop and target are both touched in one daily bar, stop is assumed first.
    A gap through the stop is filled at that day's open; target gaps are filled
    at the target (conservative limit-fill assumption). Remaining size exits at
    the horizon close. This is a bar-based approximation, not queue simulation.
    """
    if direction not in {"bullish", "bearish"}:
        raise ValueError("direction must be bullish or bearish")
    if not _valid_price(entry_price) or not _valid_price(risk_per_share):
        return {"status": "invalid_risk_or_entry"}
    if horizon_sessions <= 0 or len(exit_weights) != 3 or len(reward_multiples) != 3:
        raise ValueError("invalid staged-exit configuration")
    if not math.isclose(sum(exit_weights), 1.0, abs_tol=1e-9):
        raise ValueError("exit_weights must sum to 1")
    sign = 1 if direction == "bullish" else -1
    stop = entry_price - sign * risk_per_share
    targets = [entry_price + sign * risk_per_share * multiple for multiple in reward_multiples]
    remaining = 1.0
    realized_return = 0.0
    fills = []
    end = min(len(history), entry_index + horizon_sessions)
    exit_date = None
    exit_reason = "time_exit"
    for idx in range(entry_index, end):
        bar = history.iloc[idx]
        op, hi, lo, cl = (float(bar[k]) for k in ("open", "high", "low", "close"))
        stop_hit = (lo <= stop) if sign == 1 else (hi >= stop)
        if stop_hit:
            fill = min(op, stop) if sign == 1 else max(op, stop)
            realized_return += remaining * sign * (fill / entry_price - 1.0)
            fills.append({"date": int(bar["date"]), "kind": "stop", "weight": remaining, "price": fill})
            remaining = 0.0
            exit_date, exit_reason = int(bar["date"]), "stop"
            break
        for target, weight, multiple in zip(targets, exit_weights, reward_multiples):
            if remaining <= 1e-12:
                break
            already_filled = sum(1 for fill in fills if fill["kind"] == f"target_{multiple:g}R")
            if already_filled:
                continue
            target_hit = (hi >= target) if sign == 1 else (lo <= target)
            if target_hit:
                qty = min(weight, remaining)
                realized_return += qty * sign * (target / entry_price - 1.0)
                remaining -= qty
                fills.append({"date": int(bar["date"]), "kind": f"target_{multiple:g}R", "weight": qty, "price": target})
                exit_date = int(bar["date"])
                exit_reason = "all_targets" if remaining <= 1e-12 else "partial_targets"
    if remaining > 1e-12:
        last_idx = end - 1
        if last_idx >= entry_index:
            close = float(history.iloc[last_idx]["close"])
            realized_return += remaining * sign * (close / entry_price - 1.0)
            fills.append({"date": int(history.iloc[last_idx]["date"]), "kind": "time_exit", "weight": remaining, "price": close})
            exit_date = int(history.iloc[last_idx]["date"])
    return {
        "status": "completed",
        "gross_return_pct": round(realized_return * 100, 4),
        "exit_date": exit_date,
        "exit_reason": exit_reason,
        "stop_price": round(stop, 6),
        "target_1_price": round(targets[0], 6),
        "target_2_price": round(targets[1], 6),
        "target_3_price": round(targets[2], 6),
        "remaining_weight_pct": round(remaining * 100, 4),
        "fills": fills,
        "assumption": "daily_OHLC_stop_first_gap_stop_at_open_targets_at_limit_price",
    }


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
    valid = data["date"].notna() & (data["date"] > 0)
    valid &= ~price_missing_or_nonpositive
    valid &= ~volume_missing_or_negative & ~zero_volume
    valid &= ~high_below_low & ~open_outside_range
    # Official closing price can legitimately differ from the intraday traded range;
    # retain it for close-based exits and report the discrepancy diagnostically.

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

    # All indicator columns are causal (rolling/expanding/EMA operations use
    # only current and prior rows). Compute them once, then expose only each
    # historical prefix to signal logic. This preserves the no-lookahead
    # boundary while avoiding a full indicator recalculation on every day.
    try:
        precomputed_indicators = calculate_indicators(data)
    except (ValueError, KeyError, IndexError, TypeError):
        precomputed_indicators = None

    trades = []
    not_matured = 0
    invalid_forward_prices = 0
    seen = set()
    for signal_idx in range(min_history - 1, len(data) - 1):
        prefix = data.iloc[:signal_idx + 1].copy().reset_index(drop=True)
        try:
            if precomputed_indicators is None:
                indicators = calculate_indicators(prefix)
            else:
                indicators = precomputed_indicators.iloc[:signal_idx + 1].copy().reset_index(drop=True)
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
                atr_value = None
                if "ATR_14" in indicators.columns:
                    atr_value = pd.to_numeric(indicators["ATR_14"].iloc[-1], errors="coerce")
                risk_distance = float(atr_value) * 1.5 if _valid_price(atr_value) else float(entry_open) * 0.02
                staged = simulate_staged_exit(
                    data, entry_idx, direction, float(entry_open),
                    min(max(risk_distance, float(entry_open) * 0.005), float(entry_open) * 0.80), horizon,
                )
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
                    "staged_exit_status": staged.get("status"),
                    "staged_gross_return_pct": staged.get("gross_return_pct"),
                    "staged_exit_date": staged.get("exit_date"),
                    "staged_exit_reason": staged.get("exit_reason"),
                    "staged_stop_price": staged.get("stop_price"),
                    "staged_target_1_price": staged.get("target_1_price"),
                    "staged_target_2_price": staged.get("target_2_price"),
                    "staged_target_3_price": staged.get("target_3_price"),
                    "staged_fills": staged.get("fills"),
                    "staged_execution_assumption": staged.get("assumption"),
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





def historical_relative_strength_for_prefix(
    stock_prefix: pd.DataFrame,
    benchmark_history: dict | None = None,
    windows=(20, 60),
) -> dict:
    """Calculate same-date stock excess returns using benchmark data available by the prefix.

    Future benchmark rows are harmless: only dates present in the stock prefix
    are joined. This mirrors the live composite-score relative-strength pillar
    without leaking future index observations into historical signal dates.
    """
    benchmarks = {}
    if stock_prefix is None or stock_prefix.empty or not {"date", "close"}.issubset(stock_prefix.columns):
        return {"status": "benchmark_unavailable", "benchmarks": benchmarks}

    stock = stock_prefix[["date", "close"]].copy()
    stock["date"] = pd.to_numeric(stock["date"], errors="coerce")
    stock["close"] = pd.to_numeric(stock["close"], errors="coerce")
    stock = stock.dropna(subset=["date", "close"])
    stock = stock[(stock["date"] > 0) & (stock["close"] > 0)]
    stock = stock.drop_duplicates("date", keep="last").sort_values("date")
    if stock.empty:
        return {"status": "benchmark_unavailable", "benchmarks": benchmarks}

    for name, raw in (benchmark_history or {}).items():
        if raw is None or raw.empty or not {"date", "close"}.issubset(raw.columns):
            continue
        market = raw[["date", "close"]].copy()
        market["date"] = pd.to_numeric(market["date"], errors="coerce")
        market["close"] = pd.to_numeric(market["close"], errors="coerce")
        market = market.dropna(subset=["date", "close"])
        market = market[(market["date"] > 0) & (market["close"] > 0)]
        market = market.drop_duplicates("date", keep="last").sort_values("date")
        joined = stock.merge(
            market, on="date", how="inner", suffixes=("_stock", "_benchmark")
        ).sort_values("date").reset_index(drop=True)
        # Do not silently use a stale benchmark close when the latest stock
        # session has no matching index observation.
        if joined.empty or int(joined["date"].iloc[-1]) != int(stock["date"].iloc[-1]):
            continue
        metrics = {}
        for window in windows:
            period = int(window)
            if period <= 0 or len(joined) <= period:
                continue
            stock_return = float(joined["close_stock"].iloc[-1] / joined["close_stock"].iloc[-1-period] - 1.0)
            benchmark_return = float(joined["close_benchmark"].iloc[-1] / joined["close_benchmark"].iloc[-1-period] - 1.0)
            metrics[str(period)] = {
                "excess_return_pct": round((stock_return - benchmark_return) * 100.0, 4),
                "stock_return_pct": round(stock_return * 100.0, 4),
                "benchmark_return_pct": round(benchmark_return * 100.0, 4),
                "observations": int(len(joined)),
                "as_of_date": int(joined["date"].iloc[-1]),
            }
        if metrics:
            benchmarks[str(name)] = {"windows": metrics}

    return {
        "status": "ok" if benchmarks else "benchmark_unavailable",
        "benchmarks": benchmarks,
        "method": "same_date_joined_prefix_only_excess_return",
    }


def run_composite_score_walk_forward(history: pd.DataFrame, *,
                                    round_trip_cost_bps: float = 0.0,
                                    horizons=DEFAULT_HORIZONS,
                                    min_history: int = 120,
                                    benchmark_history: dict | None = None) -> dict:
    """Evaluate daily composite scores using prefix-only data and next-open entries.

    This single-instrument study cannot reconstruct historical breadth, client flow,
    verified Codal statements, block trades or corporate-action adjustments. Those
    pillars remain unavailable and reduce evidence coverage.
    """
    if not math.isfinite(float(round_trip_cost_bps)) or round_trip_cost_bps < 0:
        raise ValueError("round_trip_cost_bps must be finite and non-negative")
    horizons=tuple(sorted(set(int(h) for h in horizons)))
    if not horizons or any(h<=0 for h in horizons):
        raise ValueError("horizons must contain positive session counts")
    required={"date","open","high","low","close","volume"}
    if history is None or history.empty or not required.issubset(history.columns):
        return {"status":"missing_history_or_columns","trades":[],"summary":[],"audit":{"input_rows":0 if history is None else len(history)}}
    data=history.copy()
    for col in required: data[col]=pd.to_numeric(data[col],errors="coerce")
    data=data.dropna(subset=list(required))
    data=data[(data["date"]>0)&(data["open"]>0)&(data["high"]>0)&(data["low"]>0)&(data["close"]>0)&(data["volume"]>0)]
    close_outside_range = ~data["close"].between(data["low"], data["high"])
    data=data[(data["high"]>=data["low"])&data["open"].between(data["low"],data["high"])]
    data=data.sort_values("date").drop_duplicates("date",keep="last").reset_index(drop=True)
    if len(data)<min_history+max(horizons):
        return {"status":"insufficient_history","trades":[],"summary":[],"audit":{"usable_rows":len(data),"min_history":min_history,"max_horizon":max(horizons)}}
    # Indicator calculations are causal, so a single full-series pass can
    # be safely sliced to each signal date. The fallback retains the original
    # prefix calculation if an unusual input causes the precompute to fail.
    try:
        precomputed_indicators = add_volume_average(calculate_indicators(data))
    except (ValueError, KeyError, IndexError, TypeError):
        precomputed_indicators = None

    trades=[]
    skipped=0
    for signal_idx in range(min_history-1,len(data)-max(horizons)):
        prefix=data.iloc[:signal_idx+1].copy().reset_index(drop=True)
        try:
            if precomputed_indicators is None:
                indicators = add_volume_average(calculate_indicators(prefix))
            else:
                indicators = precomputed_indicators.iloc[:signal_idx + 1].copy().reset_index(drop=True)
            technical=score_latest_signal(indicators)
            if not technical.get("ready") or technical.get("score") is None:
                skipped+=1
                continue
            item={
                "score":technical["score"],
                "family_scores":technical.get("family_scores",{}),
                "price_patterns":analyze_price_patterns(prefix),
                "price_action":analyze_price_action(prefix),
                "fibonacci":analyze_fibonacci(prefix),
                "divergences":analyze_divergences(prefix,indicators),
                "advanced_analysis":{
                    "multi_timeframe":multi_timeframe_trend(prefix),
                    "volume_profile":volume_profile(prefix),
                    "risk":risk_diagnostics(prefix),
                    "relative_strength":historical_relative_strength_for_prefix(prefix, benchmark_history),
                },
                "fundamental_analysis":{"status":"unavailable","score":None},
                "money_flow":{"status":"unavailable"},
                "close":float(prefix.iloc[-1]["close"]),
                "history_quality_status":"not_reconciled_in_historical_prefix",
                "volume_audit_status":"not_audited_in_historical_prefix",
                "block_trade_status":"not_assessed",
                "corporate_actions_status":"not_verified",
            }
            composite=calculate_composite_score(item)
            score=composite.get("composite_score")
            coverage=composite.get("composite_coverage_pct",0)
            if score is None or coverage<40:
                skipped+=1
                continue
        except (ValueError,KeyError,IndexError,TypeError,ZeroDivisionError):
            skipped+=1
            continue
        entry_idx=signal_idx+1
        entry=float(data.iloc[entry_idx]["open"])
        if not _valid_price(entry):
            skipped+=1
            continue
        for horizon in horizons:
            exit_idx=entry_idx+horizon-1
            if exit_idx>=len(data): continue
            exit_price=float(data.iloc[exit_idx]["close"])
            if not _valid_price(exit_price): continue
            gross=(exit_price/entry-1)*100
            net=gross-float(round_trip_cost_bps)/100
            trades.append({
                "signal_date":int(data.iloc[signal_idx]["date"]),
                "entry_date":int(data.iloc[entry_idx]["date"]),
                "exit_date":int(data.iloc[exit_idx]["date"]),
                "horizon_sessions":horizon,
                "entry_open":entry,"exit_close":exit_price,
                "composite_score":float(score),
                "evidence_coverage_pct":float(coverage),
                "technical_score":float(technical["score"]),
                "relative_strength":item["advanced_analysis"]["relative_strength"],
                "gross_return_pct":round(gross,4),
                "round_trip_cost_bps":float(round_trip_cost_bps),
                "net_return_pct":round(net,4),
                "pillar_scores":composite["composite_components"],
                **technical_feature_columns(technical),
            })
    summary=[]
    frame=pd.DataFrame(trades)
    if not frame.empty:
        for horizon,group in frame.groupby("horizon_sessions"):
            summary.append({
                "horizon_sessions":int(horizon),"observations":int(len(group)),
                "mean_net_return_pct":round(float(group["net_return_pct"].mean()),4),
                "median_net_return_pct":round(float(group["net_return_pct"].median()),4),
                "win_rate_pct":round(float((group["net_return_pct"]>0).mean()*100),2),
                "mean_composite_score":round(float(group["composite_score"].mean()),2),
                "mean_evidence_coverage_pct":round(float(group["evidence_coverage_pct"].mean()),2),
            })
    buckets=[]
    if not frame.empty:
        bins=[0,50,60,70,80,101]
        labels=["<50","50-59.9","60-69.9","70-79.9","80-100"]
        frame=frame.copy()
        frame["score_bucket"]=pd.cut(frame["composite_score"],bins=bins,labels=labels,right=False)
        for (horizon,bucket),group in frame.groupby(["horizon_sessions","score_bucket"],observed=True):
            buckets.append({
                "horizon_sessions":int(horizon),"score_bucket":str(bucket),
                "observations":int(len(group)),
                "mean_net_return_pct":round(float(group["net_return_pct"].mean()),4),
                "median_net_return_pct":round(float(group["net_return_pct"].median()),4),
                "win_rate_pct":round(float((group["net_return_pct"]>0).mean()*100),2),
            })
    return {
        "status":"completed","trades":trades,"summary":summary,"score_buckets":buckets,
        "audit":{
            "input_rows":int(len(history)),"usable_rows":int(len(data)),
            "close_outside_high_low_rows":int(close_outside_range.sum()),
            "signals_skipped":int(skipped),"round_trip_cost_bps":float(round_trip_cost_bps),
            "horizons":list(horizons),"min_history":int(min_history),
            "lookahead_policy":"each score uses only the historical prefix through signal_date; entry at next session open; exit at close after N sessions",
            "limitations":["Single-symbol historical prefixes cannot reconstruct point-in-time market breadth or investor-flow snapshots.",
                "Verified historical Codal statement vintages are unavailable in this run; fundamentals are excluded.",
                "Block-trade and canceled-trade history is not fully reconciled; corporate-action adjusted prices are not verified.",
                "This is a time-series diagnostic, not an unbiased cross-sectional portfolio backtest."],
        },
    }
