"""Run the walk-forward backtest on the latest independent scanner shortlists.

The runner evaluates every instrument in the current stock and fund shortlist
when max_per_universe=0. This is broader than a tiny pilot sample, but it is
still shortlist-based and must not be described as a full-market backtest.
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import pandas as pd
import requests

from data.backtest import DEFAULT_HORIZONS, run_walk_forward_backtest, run_composite_score_walk_forward
from data.backtest_validation import chronological_holdout_validation
from data.score_governance import evaluate_score_governance
from data.winner_feature_research import summarize_winner_feature_associations
from data.market_data import get_daily_history, get_index_history, get_corporate_action_events
from data.historical_analysis import apply_inferred_price_adjustments
from execution_model import apply_liquidity_execution_audit
from data.portfolio_backtest import simulate_long_only_portfolio
from data.benchmark import BENCHMARK_INSTRUMENTS

REPORT_DIR = Path("reports")
DEFAULT_MAX_PER_UNIVERSE = 0
DEFAULT_LOOKBACK = 500
# A configurable 1% round-trip stress assumption; not a claim about exact broker fees.
DEFAULT_ROUND_TRIP_COST_BPS = 100
DEFAULT_MAX_DAILY_PARTICIPATION = 0.01
DEFAULT_POSITION_ADV_FRACTION = 0.01
# TSETMC historical prices are in rial; 3 billion IRR = 300 million toman.
DEFAULT_PORTFOLIO_STARTING_CAPITAL = 3_000_000_000.0
DEFAULT_PORTFOLIO_MAX_POSITIONS = 5
DEFAULT_PORTFOLIO_MAX_POSITION_PCT = 0.20
DEFAULT_PORTFOLIO_RISK_PER_TRADE_PCT = 0.01
DEFAULT_PORTFOLIO_SECTOR_CAP_PCT = 0.40
DEFAULT_MAX_CONSECUTIVE_TRANSPORT_FAILURES = 5


class ConsecutiveTransportFailureCircuitBreaker:
    """Stop optional backtests quickly when the historical-data provider is down."""

    def __init__(self, threshold: int = DEFAULT_MAX_CONSECUTIVE_TRANSPORT_FAILURES):
        if not isinstance(threshold, int) or threshold < 1:
            raise ValueError("circuit-breaker threshold must be a positive integer")
        self.threshold = threshold
        self.consecutive_failures = 0

    def record_success(self) -> None:
        self.consecutive_failures = 0

    def record_failure(self, error: Exception) -> bool:
        if isinstance(error, (requests.Timeout, requests.ConnectionError)):
            self.consecutive_failures += 1
        else:
            self.consecutive_failures = 0
        return self.consecutive_failures >= self.threshold


def _select_universe(path: Path, limit: int) -> list[dict]:
    if not path.exists():
        return []
    frame = pd.read_csv(path, dtype={"symbol": "string", "ins_code": "string"})
    required = {"symbol", "ins_code"}
    if not required.issubset(frame.columns):
        raise ValueError(f"{path} must contain columns {sorted(required)}")
    if limit > 0:
        frame = frame.head(limit)
    rows = []
    seen = set()
    for _, row in frame.iterrows():
        code = str(row.get("ins_code", "")).strip()
        symbol = str(row.get("symbol", code)).strip()
        if not code or code.lower() == "nan" or code in seen:
            continue
        seen.add(code)
        industry_code = str(row.get("industry_code", "")).strip()
        rows.append({
            "symbol": symbol,
            "ins_code": code,
            "industry_code": industry_code if industry_code.lower() != "nan" else "",
        })
    return rows


def _json_safe(value):
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, TypeError):
            pass
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _write_checkpoint(processed: int, total: int, started: float,
                     trades: list, summaries: list, composite_trades: list,
                     composite_summaries: list, audits: list, errors: list) -> None:
    """Persist partial backtest output so a timeout never erases completed work."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    outputs = {
        "backtest_trades_partial.csv": trades,
        "backtest_summary_partial.csv": summaries,
        "composite_score_walkforward_trades_partial.csv": composite_trades,
        "composite_score_walkforward_summary_partial.csv": composite_summaries,
        "backtest_audit_partial.csv": audits,
    }
    for filename, rows in outputs.items():
        target = REPORT_DIR / filename
        temporary = target.with_suffix(target.suffix + ".tmp")
        pd.DataFrame(rows).to_csv(temporary, index=False, encoding="utf-8-sig")
        temporary.replace(target)
    checkpoint = {
        "status": "in_progress",
        "processed_instruments": processed,
        "total_instruments": total,
        "error_count": len(errors),
        "elapsed_seconds": round(time.perf_counter() - started, 2),
        "errors": errors,
    }
    target = REPORT_DIR / "backtest_checkpoint.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(_json_safe(checkpoint), ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)


def run_market_backtest(max_per_universe: int = DEFAULT_MAX_PER_UNIVERSE,
                        lookback: int = DEFAULT_LOOKBACK,
                        round_trip_cost_bps: float = DEFAULT_ROUND_TRIP_COST_BPS,
                        max_daily_participation: float = DEFAULT_MAX_DAILY_PARTICIPATION,
                        position_adv_fraction: float = DEFAULT_POSITION_ADV_FRACTION,
                        portfolio_starting_capital: float = DEFAULT_PORTFOLIO_STARTING_CAPITAL,
                        portfolio_max_positions: int = DEFAULT_PORTFOLIO_MAX_POSITIONS,
                        portfolio_max_position_pct: float = DEFAULT_PORTFOLIO_MAX_POSITION_PCT,
                        portfolio_risk_per_trade_pct: float = DEFAULT_PORTFOLIO_RISK_PER_TRADE_PCT,
                        portfolio_sector_cap_pct: float = DEFAULT_PORTFOLIO_SECTOR_CAP_PCT,
                        max_consecutive_transport_failures: int = DEFAULT_MAX_CONSECUTIVE_TRANSPORT_FAILURES) -> dict:
    if not isinstance(max_consecutive_transport_failures, int) or max_consecutive_transport_failures < 1:
        raise ValueError("max_consecutive_transport_failures must be a positive integer")
    if max_per_universe < 0:
        raise ValueError("max_per_universe must be zero (all shortlist rows) or positive")
    if lookback < 61:
        raise ValueError("lookback must be at least 61 sessions")
    if not math.isfinite(float(round_trip_cost_bps)) or round_trip_cost_bps < 0:
        raise ValueError("round_trip_cost_bps must be finite and non-negative")
    if not 0 < float(max_daily_participation) <= 1:
        raise ValueError("max_daily_participation must be in (0, 1]")
    if not 0 < float(position_adv_fraction) <= 1:
        raise ValueError("position_adv_fraction must be in (0, 1]")
    if not math.isfinite(float(portfolio_starting_capital)) or portfolio_starting_capital <= 0:
        raise ValueError("portfolio_starting_capital must be finite and positive")
    if not isinstance(portfolio_max_positions, int) or portfolio_max_positions < 1:
        raise ValueError("portfolio_max_positions must be a positive integer")
    for name, value in (
        ("portfolio_max_position_pct", portfolio_max_position_pct),
        ("portfolio_risk_per_trade_pct", portfolio_risk_per_trade_pct),
        ("portfolio_sector_cap_pct", portfolio_sector_cap_pct),
    ):
        if not math.isfinite(float(value)) or not 0 < float(value) <= 1:
            raise ValueError(f"{name} must be in (0, 1]")

    stock_candidate_path = REPORT_DIR / "backtest_candidates.csv"
    if not stock_candidate_path.exists():
        stock_candidate_path = REPORT_DIR / "top_candidates.csv"
    fund_candidate_path = REPORT_DIR / "fund_backtest_candidates.csv"
    if not fund_candidate_path.exists():
        fund_candidate_path = REPORT_DIR / "fund_candidates.csv"

    universes = {
        "stock": _select_universe(stock_candidate_path, max_per_universe),
        "fund": _select_universe(fund_candidate_path, max_per_universe),
    }
    all_trades, all_summaries, all_composite_trades, all_composite_summaries, all_composite_buckets, audits, errors = [], [], [], [], [], [], []
    price_history_by_ins_code = {}
    industry_by_ins_code = {}
    total = sum(len(items) for items in universes.values())
    processed = 0
    started = time.perf_counter()
    transport_breaker = ConsecutiveTransportFailureCircuitBreaker(max_consecutive_transport_failures)
    circuit_breaker_triggered = False

    # Use the same provider-event/reference-price adjustment policy as the
    # scanner. The source is not exchange-certified, so every adjustment stays
    # explicitly unverified in the backtest audit.
    try:
        corporate_action_snapshot = get_corporate_action_events()
    except Exception as exc:
        corporate_action_snapshot = {
            "status": "unavailable",
            "source_counts": {},
            "instrument_count": 0,
            "errors": [f"{type(exc).__name__}: {exc}"],
            "events_by_ins_code": {},
        }
    corporate_action_index = corporate_action_snapshot.get("events_by_ins_code", {})

    benchmark_history = {}
    benchmark_fetch_audit = {}
    for benchmark_name, benchmark_code in BENCHMARK_INSTRUMENTS.items():
        try:
            benchmark_frame = get_index_history(benchmark_code)
            if benchmark_frame is not None and not benchmark_frame.empty:
                benchmark_history[benchmark_name] = benchmark_frame
                benchmark_fetch_audit[benchmark_name] = {
                    "status": "available",
                    "instrument_code": benchmark_code,
                    "rows": int(len(benchmark_frame)),
                    "first_date": int(benchmark_frame["date"].min()),
                    "last_date": int(benchmark_frame["date"].max()),
                }
            else:
                benchmark_fetch_audit[benchmark_name] = {
                    "status": "unavailable",
                    "instrument_code": benchmark_code,
                    "reason": "empty_index_history",
                }
        except Exception as benchmark_exc:
            benchmark_fetch_audit[benchmark_name] = {
                "status": "unavailable",
                "instrument_code": benchmark_code,
                "error": f"{type(benchmark_exc).__name__}: {benchmark_exc}",
            }
    print(
        "BACKTEST_BENCHMARK_DATA: "
        + json.dumps(benchmark_fetch_audit, ensure_ascii=False),
        flush=True,
    )

    print(
        "BACKTEST_CORPORATE_ACTION_FEED: "
        + json.dumps({
            key: value for key, value in corporate_action_snapshot.items()
            if key != "events_by_ins_code"
        }, ensure_ascii=False),
        flush=True,
    )

    for instrument_type, items in universes.items():
        print(f"Backtesting {instrument_type} shortlist: {len(items)} instruments", flush=True)
        for item in items:
            processed += 1
            instrument_started = time.perf_counter()
            print(
                f"Backtest instrument start: {processed}/{total} | {instrument_type} "
                f"{item['symbol']} | ins_code={item['ins_code']}",
                flush=True,
            )
            try:
                history = get_daily_history(item["ins_code"], pause=0, preserve_invalid=True)
                transport_breaker.record_success()
                if not history.empty:
                    history = history.tail(lookback).reset_index(drop=True)
                event_bundle = (
                    corporate_action_index.get(str(item["ins_code"]).strip(), {})
                    if isinstance(corporate_action_index, dict) else {}
                )
                try:
                    history, adjustment_audit = apply_inferred_price_adjustments(
                        history, event_bundle
                    )
                except Exception as adjustment_exc:
                    adjustment_audit = {
                        "status": "unavailable",
                        "adjustment_verification_status": "unverified",
                        "error": f"{type(adjustment_exc).__name__}: {adjustment_exc}",
                    }
                    print(
                        f"BACKTEST_ADJUSTMENT_ERROR: {item['symbol']} | "
                        f"{adjustment_audit['error']}",
                        flush=True,
                    )
                if not history.empty:
                    price_history_by_ins_code[str(item["ins_code"]).strip()] = history[["date", "close"]].copy()
                    if item.get("industry_code"):
                        industry_by_ins_code[str(item["ins_code"]).strip()] = str(item["industry_code"])
                if history.empty:
                    result = {
                        "status": "missing_history", "trades": [], "summary": [],
                        "audit": {"input_rows": 0, "usable_rows": 0},
                    }
                else:
                    result = run_walk_forward_backtest(
                        history,
                        instrument_type=instrument_type,
                        round_trip_cost_bps=round_trip_cost_bps,
                    )
                    if instrument_type == "stock":
                        composite_result = run_composite_score_walk_forward(
                            history, round_trip_cost_bps=round_trip_cost_bps,
                            benchmark_history=benchmark_history,
                        )
                        for trade in composite_result.get("trades", []):
                            trade["symbol"] = item["symbol"]
                            trade["ins_code"] = item["ins_code"]
                        for summary in composite_result.get("summary", []):
                            summary["symbol"] = item["symbol"]
                            summary["ins_code"] = item["ins_code"]
                        all_composite_trades.extend(composite_result.get("trades", []))
                        all_composite_summaries.extend(composite_result.get("summary", []))
                        for bucket in composite_result.get("score_buckets", []):
                            all_composite_buckets.append({**bucket, "symbol": item["symbol"], "ins_code": item["ins_code"]})
                        result["composite_score_walk_forward"] = {
                            **composite_result.get("audit", {}),
                            "corporate_action_adjustment": adjustment_audit,
                        }
                result.setdefault("audit", {})["corporate_action_adjustment"] = adjustment_audit
                result["audit"]["corporate_action_feed_status"] = corporate_action_snapshot.get(
                    "status", "unavailable"
                )
                for trade in result.get("trades", []):
                    trade.update(apply_liquidity_execution_audit(
                        trade, history,
                        max_daily_participation=max_daily_participation,
                        position_adv_fraction=position_adv_fraction,
                    ))
                    trade["symbol"] = item["symbol"]
                    trade["ins_code"] = item["ins_code"]
                    trade["industry_code"] = item.get("industry_code", "")
                for summary in result.get("summary", []):
                    summary["symbol"] = item["symbol"]
                    summary["ins_code"] = item["ins_code"]
                all_trades.extend(result.get("trades", []))
                all_summaries.extend(result.get("summary", []))
                audits.append({
                    "instrument_type": instrument_type,
                    **item,
                    "status": result.get("status"),
                    **result.get("audit", {}),
                })
                print(
                    f"Backtest progress: {processed}/{total} | {instrument_type} "
                    f"{item['symbol']} | status={result.get('status')} | "
                    f"trades={len(result.get('trades', []))}",
                    flush=True,
                )
            except Exception as exc:
                errors.append({
                    "instrument_type": instrument_type, **item,
                    "error": f"{type(exc).__name__}: {exc}",
                })
                print(f"Backtest error for {item['symbol']}: {errors[-1]['error']}", flush=True)
                if transport_breaker.record_failure(exc):
                    circuit_breaker_triggered = True
                    print(
                        "BACKTEST_DATA_SOURCE_CIRCUIT_BREAKER: "
                        + json.dumps({
                            "status": "opened",
                            "consecutive_transport_failures": transport_breaker.consecutive_failures,
                            "threshold": transport_breaker.threshold,
                            "processed_instruments": processed,
                            "remaining_instruments": total - processed,
                            "action": "stop_fetching; preserve partial outputs; do not treat as completed validation",
                        }, ensure_ascii=False),
                        flush=True,
                    )

            elapsed = round(time.perf_counter() - instrument_started, 2)
            print(
                f"Backtest instrument end: {processed}/{total} | {item['symbol']} "
                f"| elapsed_seconds={elapsed}",
                flush=True,
            )
            if processed % 5 == 0 or processed == total:
                _write_checkpoint(
                    processed, total, started, all_trades, all_summaries,
                    all_composite_trades, all_composite_summaries, audits, errors,
                )
                print(f"Backtest checkpoint saved: {processed}/{total}", flush=True)
            if circuit_breaker_triggered:
                break
        if circuit_breaker_triggered:
            break

    skipped_instruments = []
    if circuit_breaker_triggered:
        remaining_to_skip = max(0, total - processed)
        for kind, rows in universes.items():
            for row in rows:
                if len(skipped_instruments) >= remaining_to_skip:
                    break
                # The current failing instrument is already counted as processed.
                if any(a.get("ins_code") == row.get("ins_code") for a in audits) or any(
                    e.get("ins_code") == row.get("ins_code") for e in errors
                ):
                    continue
                skipped_instruments.append({"instrument_type": kind, **row,
                                            "status": "skipped_after_data_source_circuit_breaker"})
            if len(skipped_instruments) >= remaining_to_skip:
                break

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    trades_path = REPORT_DIR / "backtest_trades.csv"
    summary_path = REPORT_DIR / "backtest_summary.csv"
    audit_path = REPORT_DIR / "backtest_audit.json"
    composite_trades_path = REPORT_DIR / "composite_score_walkforward_trades.csv"
    composite_summary_path = REPORT_DIR / "composite_score_walkforward_summary.csv"
    composite_buckets_path = REPORT_DIR / "composite_score_walkforward_buckets.csv"
    pd.DataFrame(all_trades).to_csv(trades_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(all_summaries).to_csv(summary_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(all_composite_trades).to_csv(composite_trades_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(all_composite_summaries).to_csv(composite_summary_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(all_composite_buckets).to_csv(composite_buckets_path, index=False, encoding="utf-8-sig")

    # Separate staged-exit evaluation and cost sensitivity. These results use
    # conservative daily-bar fills and remain distinct from fixed-close baseline.
    staged_frame = pd.DataFrame(all_trades)
    staged_summary_rows = []
    cost_sensitivity_rows = []
    if not staged_frame.empty and "staged_gross_return_pct" in staged_frame.columns:
        staged_frame = staged_frame.dropna(subset=["staged_gross_return_pct"])
        for (instrument_type, horizon), group in staged_frame.groupby(["instrument_type", "horizon_sessions"]):
            gross = pd.to_numeric(group["staged_gross_return_pct"], errors="coerce").dropna()
            liquidity_gross = pd.to_numeric(group.get("liquidity_adjusted_gross_return_pct"), errors="coerce")
            for cost_bps in (50, 100, 150, 200):
                net = liquidity_gross.dropna() - cost_bps / 100.0
                cost_sensitivity_rows.append({
                    "instrument_type": instrument_type,
                    "horizon_sessions": int(horizon),
                    "cost_bps_round_trip": cost_bps,
                    "observations": int(len(net)),
                    "execution_model": "1% of 20-session ADV position; 1% daily-volume participation; unfilled shares receive zero P&L",
                    "mean_net_return_pct": round(float(net.mean()), 4) if len(net) else None,
                    "median_net_return_pct": round(float(net.median()), 4) if len(net) else None,
                    "win_rate_pct": round(float((net > 0).mean() * 100), 2) if len(net) else None,
                })
            net = gross - round_trip_cost_bps / 100.0
            staged_summary_rows.append({
                "instrument_type": instrument_type,
                "horizon_sessions": int(horizon),
                "observations": int(len(net)),
                "mean_staged_gross_return_pct": round(float(gross.mean()), 4) if len(gross) else None,
                "mean_staged_net_return_pct": round(float(net.mean()), 4) if len(net) else None,
                "median_staged_net_return_pct": round(float(net.median()), 4) if len(net) else None,
                "win_rate_pct": round(float((net > 0).mean() * 100), 2) if len(net) else None,
                "stop_exit_pct": round(float((group["staged_exit_reason"] == "stop").mean() * 100), 2),
                "mean_liquidity_adjusted_gross_return_pct": round(float(liquidity_gross.mean()), 4) if liquidity_gross.notna().any() else None,
                "mean_liquidity_adjusted_net_return_pct": round(float((liquidity_gross.dropna() - round_trip_cost_bps / 100.0).mean()), 4) if liquidity_gross.notna().any() else None,
                "liquidity_adjusted_win_rate_pct": round(float(((liquidity_gross.dropna() - round_trip_cost_bps / 100.0) > 0).mean() * 100), 2) if liquidity_gross.notna().any() else None,
                "mean_fill_ratio_pct": round(float(pd.to_numeric(group["liquidity_fill_ratio_pct"], errors="coerce").mean()), 2) if "liquidity_fill_ratio_pct" in group else None,
                "incomplete_fill_pct": round(float((pd.to_numeric(group["liquidity_unfilled_weight_pct"], errors="coerce") > 0).mean() * 100), 2) if "liquidity_unfilled_weight_pct" in group else None,
                "assumption": "daily OHLC; stop first on same-bar stop/target; gap stop at open; target at limit; 40/30/30 at 2R/3R/4R",
            })
    staged_summary_path = REPORT_DIR / "backtest_staged_exit_summary.csv"
    cost_sensitivity_path = REPORT_DIR / "backtest_cost_sensitivity.csv"
    pd.DataFrame(staged_summary_rows).to_csv(staged_summary_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(cost_sensitivity_rows).to_csv(cost_sensitivity_path, index=False, encoding="utf-8-sig")

    # A separate cash-equity portfolio simulation. It deliberately excludes
    # bearish signals (no short-selling assumption), uses actual capital/cash,
    # limits simultaneous holdings, sizes by stop risk, caps each position by
    # 1%-ADV reference shares, and enforces an industry-code concentration cap.
    portfolio_result = simulate_long_only_portfolio(
        pd.DataFrame(all_trades),
        price_history_by_ins_code,
        industry_by_ins_code,
        benchmark_history=benchmark_history,
        starting_capital=portfolio_starting_capital,
        max_positions=portfolio_max_positions,
        max_position_pct=portfolio_max_position_pct,
        risk_per_trade_pct=portfolio_risk_per_trade_pct,
        sector_cap_pct=portfolio_sector_cap_pct,
    )
    portfolio_summary_path = REPORT_DIR / "portfolio_backtest_summary.csv"
    portfolio_equity_path = REPORT_DIR / "portfolio_backtest_equity_curve.csv"
    portfolio_trades_path = REPORT_DIR / "portfolio_backtest_trades.csv"
    pd.DataFrame(portfolio_result.get("summary", [])).to_csv(
        portfolio_summary_path, index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(portfolio_result.get("equity_curves", [])).to_csv(
        portfolio_equity_path, index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(portfolio_result.get("trades", [])).to_csv(
        portfolio_trades_path, index=False, encoding="utf-8-sig"
    )

    # Pool per-symbol score buckets to expose whether higher scores actually
    # correspond to better forward outcomes; do not auto-fit weights on this
    # shortlist-biased sample.
    pooled_calibration_rows = []
    bucket_frame = pd.DataFrame(all_composite_trades)
    if not bucket_frame.empty:
        bucket_frame["score_bucket"] = pd.cut(
            pd.to_numeric(bucket_frame["composite_score"], errors="coerce"),
            bins=[0, 50, 60, 70, 80, 101],
            labels=["<50", "50-59.9", "60-69.9", "70-79.9", "80-100"],
            right=False,
        )
        for (horizon, bucket), group in bucket_frame.groupby(["horizon_sessions", "score_bucket"], observed=True):
            returns = pd.to_numeric(group["net_return_pct"], errors="coerce").dropna()
            pooled_calibration_rows.append({
                "horizon_sessions": int(horizon),
                "score_bucket": str(bucket),
                "observations": int(len(returns)),
                "mean_net_return_pct": round(float(returns.mean()), 4) if len(returns) else None,
                "median_net_return_pct": round(float(returns.median()), 4) if len(returns) else None,
                "win_rate_pct": round(float((returns > 0).mean() * 100), 2) if len(returns) else None,
                "mean_score": round(float(pd.to_numeric(group["composite_score"], errors="coerce").mean()), 2),
            })
    calibration_path = REPORT_DIR / "composite_score_pooled_calibration.csv"
    pd.DataFrame(pooled_calibration_rows).to_csv(calibration_path, index=False, encoding="utf-8-sig")

    # Chronological holdout with an exit-date embargo. This remains a
    # shortlist-based diagnostic and is deliberately not used to fit weights.
    temporal_validation = chronological_holdout_validation(bucket_frame)
    winner_feature_research = summarize_winner_feature_associations(
        bucket_frame,
        test_start_signal_date=(temporal_validation.get("audit") or {}).get("split_signal_date"),
        required_horizons=DEFAULT_HORIZONS,
    )
    winner_feature_json_path = REPORT_DIR / "winner_technical_feature_research.json"
    winner_feature_csv_path = REPORT_DIR / "winner_technical_feature_associations.csv"
    winner_feature_json_path.write_text(
        json.dumps(_json_safe(winner_feature_research), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    pd.DataFrame(winner_feature_research.get("rows", [])).to_csv(
        winner_feature_csv_path, index=False, encoding="utf-8-sig"
    )
    print(
        "WINNER_FEATURE_RESEARCH: "
        + json.dumps(_json_safe(winner_feature_research.get("audit", {})), ensure_ascii=False),
        flush=True,
    )
    temporal_summary_path = REPORT_DIR / "composite_score_temporal_validation.csv"
    temporal_buckets_path = REPORT_DIR / "composite_score_temporal_validation_buckets.csv"
    pd.DataFrame(temporal_validation.get("summary", [])).to_csv(
        temporal_summary_path, index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(temporal_validation.get("score_buckets", [])).to_csv(
        temporal_buckets_path, index=False, encoding="utf-8-sig"
    )
    score_governance = evaluate_score_governance(
        temporal_validation.get("summary", []),
        temporal_validation.get("score_buckets", []),
        validation_audit=temporal_validation.get("audit", {}),
        data_errors=len(errors),
    )
    score_governance_path = REPORT_DIR / "composite_score_governance.json"
    score_governance_path.write_text(
        json.dumps(_json_safe(score_governance), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        "SCORE_GOVERNANCE: "
        + json.dumps(_json_safe(score_governance), ensure_ascii=False),
        flush=True,
    )

    report = {
        "status": "partial_data_source_unavailable" if circuit_breaker_triggered else "completed",
        "data_source_circuit_breaker": {
            "triggered": circuit_breaker_triggered,
            "threshold": transport_breaker.threshold,
            "consecutive_transport_failures": transport_breaker.consecutive_failures,
            "skipped_instrument_count": len(skipped_instruments),
            "skipped_instruments": skipped_instruments,
            "partial_results_are_not_valid_for_score_governance": circuit_breaker_triggered,
        },
        "generated_at_utc": pd.Timestamp.now(tz="UTC").isoformat(),
        "selection": {
            "source": "latest scanner research-candidate artifacts",
            "stock_candidate_file": stock_candidate_path.name,
            "fund_candidate_file": fund_candidate_path.name,
            "max_per_universe": max_per_universe,
            "universe_scope": "all rows in current stock/fund research candidate lists" if max_per_universe == 0 else "top N rows per research candidate list",
            "stock_instruments": len(universes["stock"]),
            "fund_instruments": len(universes["fund"]),
            "lookback_sessions": lookback,
            "corporate_action_adjustment_policy": (
                "TSETMC price/share-change events plus priceYesterday reference-break fallback; "
                "retrospective adjustments are applied to OHLC prices but remain unverified"
            ),
            "round_trip_cost_bps": float(round_trip_cost_bps),
            "cost_assumption_note": "Configurable research stress assumption; verify actual broker/exchange fees and slippage separately.",
            "horizons_sessions": list(DEFAULT_HORIZONS),
            "entry": "next session open",
            "baseline_exit": "close after N holding sessions",
            "staged_exit": "40/30/30 at 2R/3R/4R; ATR(14)*1.5 initial stop; same-bar stop-first; gap stop at open; target at limit; remaining size at horizon close",
            "staged_exit_note": "OHLC bar simulation is conservative but cannot model intraday path, price-limit queues, order-book depth or exchange priority. A separate normalized liquidity audit uses a 1% of 20-session ADV reference position and 1% daily-volume participation cap; unfilled quantity receives zero credited P&L.",
            "cost_sensitivity_bps": [50, 100, 150, 200],
            "liquidity_execution_assumptions": {
                "reference_position_fraction_of_20d_adv": float(position_adv_fraction),
                "maximum_daily_volume_participation": float(max_daily_participation),
                "unfilled_quantity_pnl_credit": 0.0,
            },
            "benchmark_instruments": BENCHMARK_INSTRUMENTS,
            "portfolio_assumptions": {
                "starting_capital": float(portfolio_starting_capital),
                "max_positions": int(portfolio_max_positions),
                "max_position_pct": float(portfolio_max_position_pct),
                "risk_per_trade_pct": float(portfolio_risk_per_trade_pct),
                "sector_cap_pct": float(portfolio_sector_cap_pct),
                "eligible_directions": ["bullish"],
                "eligible_instrument_type": "stock",
            },
        },
        "corporate_action_feed": {
            key: value for key, value in corporate_action_snapshot.items()
            if key != "events_by_ins_code"
        },
        "processed_instruments": processed,
        "error_count": len(errors),
        "trade_count": len(all_trades),
        "summary_rows": len(all_summaries),
        "long_only_portfolio_backtest": {
            "status": portfolio_result.get("status"),
            "summary_rows": len(portfolio_result.get("summary", [])),
            "audit": portfolio_result.get("audit", {}),
            "benchmark_fetch_audit": benchmark_fetch_audit,
            "summary_csv": str(portfolio_summary_path),
            "equity_curve_csv": str(portfolio_equity_path),
            "trades_csv": str(portfolio_trades_path),
        },
        "composite_score_walk_forward": {
            "trade_rows": len(all_composite_trades),
            "summary_rows": len(all_composite_summaries),
            "score_bucket_rows": len(all_composite_buckets),
            "score_buckets_csv": str(composite_buckets_path),
            "pooled_calibration_csv": str(calibration_path),
            "pooled_calibration_rows": len(pooled_calibration_rows),
            "trades_csv": str(composite_trades_path),
            "summary_csv": str(composite_summary_path),
            "purpose": "Evaluate provisional composite score buckets with prefix-only data; not a validated strategy.",
            "temporal_validation_status": temporal_validation.get("status"),
            "temporal_validation_audit": temporal_validation.get("audit", {}),
            "temporal_validation_summary_csv": str(temporal_summary_path),
            "temporal_validation_buckets_csv": str(temporal_buckets_path),
            "score_governance": score_governance,
            "score_governance_json": str(score_governance_path),
            "winner_feature_research_json": str(winner_feature_json_path),
            "winner_feature_associations_csv": str(winner_feature_csv_path),
        },
        "audits": audits,
        "errors": errors,
        "interpretation_warnings": [
            "This run tests the wider current-snapshot research candidate lists, not a point-in-time full-market universe.",
            "Shortlist selection introduces selection bias; these results must not be presented as an unbiased market-wide strategy backtest.",
            "TSETMC historical daily bars do not independently prove that all canceled trades were removed from every historical session.",
            "Block trades are not merged into regular-session volume; historical block/cancellation reconciliation remains a separate data-quality task.",
            "Historical OHLC prices are adjusted using TSETMC provider events plus priceYesterday fallback; all adjustments remain unverified and are not an exchange-certified total-return series.",
            "The configured round-trip cost is a research stress assumption, not a verified fee schedule; run multiple cost/slippage scenarios before interpreting net returns.",
            "Staged exits include a normalized 1%-of-ADV position and 1%-of-daily-volume participation audit; unfilled quantity receives zero credited P&L, but actual order-book queue priority and price-limit fills are not observable from daily OHLCV.",
            "Elliott detections are heuristic candidates, not definitive wave counts.",
            "The long-only portfolio simulation excludes bearish signals; it is a shortlist-based research approximation, not a full-market or order-book-accurate result.",
            "Composite and technical scores are not approved for entry promotion unless the fail-closed chronological holdout score-governance report explicitly passes all horizons.",
            "Benchmark comparisons use point-in-time as-of daily closes; any unavailable benchmark is explicitly reported as unavailable.",
        ],
        "files": {
            "trades_csv": str(trades_path),
            "summary_csv": str(summary_path),
            "composite_score_trades_csv": str(composite_trades_path),
            "composite_score_summary_csv": str(composite_summary_path),
            "composite_score_buckets_csv": str(composite_buckets_path),
            "staged_exit_summary_csv": str(staged_summary_path),
            "cost_sensitivity_csv": str(cost_sensitivity_path),
            "pooled_score_calibration_csv": str(calibration_path),
            "temporal_validation_summary_csv": str(temporal_summary_path),
            "temporal_validation_buckets_csv": str(temporal_buckets_path),
            "score_governance_json": str(score_governance_path),
            "portfolio_summary_csv": str(portfolio_summary_path),
            "portfolio_equity_curve_csv": str(portfolio_equity_path),
            "portfolio_trades_csv": str(portfolio_trades_path),
        },
        "elapsed_seconds": round(time.perf_counter() - started, 2),
    }
    audit_path.write_text(
        json.dumps(_json_safe(report), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    # Finalize the checkpoint as well as the main audit report. The last
    # periodic checkpoint is otherwise left marked in_progress even after a
    # successful run, which makes downstream monitoring ambiguous.
    final_checkpoint = {
        "status": report["status"],
        "data_source_circuit_breaker": report["data_source_circuit_breaker"],
        "skipped_instrument_count": len(skipped_instruments),
        "processed_instruments": processed,
        "total_instruments": total,
        "error_count": len(errors),
        "elapsed_seconds": report["elapsed_seconds"],
        "completed_at_utc": report["generated_at_utc"],
        "report_file": str(audit_path),
        "errors": errors,
    }
    checkpoint_path = REPORT_DIR / "backtest_checkpoint.json"
    checkpoint_tmp = checkpoint_path.with_suffix(".json.tmp")
    checkpoint_tmp.write_text(
        json.dumps(_json_safe(final_checkpoint), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    checkpoint_tmp.replace(checkpoint_path)
    print(json.dumps({
        "status": report["status"],
        "processed_instruments": processed,
        "trade_count": len(all_trades),
        "summary_rows": len(all_summaries),
        "errors": len(errors),
        "files": report["files"],
    }, ensure_ascii=False), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-per-universe", type=int, default=DEFAULT_MAX_PER_UNIVERSE,
                        help="Top N per universe; 0 means every row in the shortlist CSV.")
    parser.add_argument("--lookback", type=int, default=DEFAULT_LOOKBACK,
                        help="Maximum daily bars per instrument.")
    parser.add_argument("--cost-bps", type=float, default=DEFAULT_ROUND_TRIP_COST_BPS,
                        help="Round-trip trading cost in basis points; 100 bps = 1%%.")
    parser.add_argument("--max-daily-participation", type=float, default=DEFAULT_MAX_DAILY_PARTICIPATION,
                        help="Maximum modeled daily fills as a fraction of daily volume; default 0.01 = 1%.")
    parser.add_argument("--position-adv-fraction", type=float, default=DEFAULT_POSITION_ADV_FRACTION,
                        help="Reference position as a fraction of prior 20-session ADV; default 0.01 = 1%.")
    parser.add_argument(
        "--portfolio-starting-capital", type=float,
        default=DEFAULT_PORTFOLIO_STARTING_CAPITAL,
        help="Starting portfolio capital in rial (IRR); default 3,000,000,000 = 300 million toman.",
    )
    parser.add_argument("--portfolio-max-positions", type=int, default=DEFAULT_PORTFOLIO_MAX_POSITIONS)
    parser.add_argument("--portfolio-max-position-pct", type=float, default=DEFAULT_PORTFOLIO_MAX_POSITION_PCT)
    parser.add_argument("--portfolio-risk-per-trade-pct", type=float, default=DEFAULT_PORTFOLIO_RISK_PER_TRADE_PCT)
    parser.add_argument("--portfolio-sector-cap-pct", type=float, default=DEFAULT_PORTFOLIO_SECTOR_CAP_PCT)
    parser.add_argument("--max-consecutive-transport-failures", type=int,
                        default=DEFAULT_MAX_CONSECUTIVE_TRANSPORT_FAILURES,
                        help="Stop the optional backtest after this many consecutive TSETMC transport failures.")
    args = parser.parse_args()
    report = run_market_backtest(
        args.max_per_universe, args.lookback, args.cost_bps,
        args.max_daily_participation, args.position_adv_fraction,
        args.portfolio_starting_capital, args.portfolio_max_positions,
        args.portfolio_max_position_pct, args.portfolio_risk_per_trade_pct,
        args.portfolio_sector_cap_pct, args.max_consecutive_transport_failures,
    )
    if report.get("status") != "completed":
        raise SystemExit(
            "BACKTEST_INCOMPLETE: partial artifacts were saved, but data-source outage "
            "prevented a complete walk-forward validation."
        )


if __name__ == "__main__":
    main()
