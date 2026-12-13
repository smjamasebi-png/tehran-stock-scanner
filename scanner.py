"""Multi-symbol Tehran market technical screener.

Scores use validated daily history. Trade levels are mechanical chart references,
not personalized advice or automatic orders.
"""
from __future__ import annotations

import faulthandler
import gc
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

import numpy as np
import pandas as pd

from data.market_data import get_market_watch, get_daily_history, get_trade_history, get_client_type_all, get_corporate_action_events
from data.trade_data import audit_trade_history
from data.data_quality import check_history, prepare_history
from data.indicators import calculate_indicators
from data.advanced_analysis import multi_timeframe_trend, volume_profile, risk_diagnostics, market_breadth, relative_strength, classify_market_regime
from data.flow_analysis import index_client_type_rows, summarize_client_type
from data.price_patterns import analyze_price_patterns
from data.price_action import analyze_price_action
from data.fibonacci import analyze_fibonacci
from data.divergence import analyze_divergences
from data.scoring import add_volume_average, score_latest_signal
from data.fund_scoring import score_fund_history
from data.fund_universe import build_target_fund_universe
from data.codal_data import enrich_shortlist_with_codal
from data.candidate_lists import build_candidate_lists
from data.composite_scoring import calculate_composite_score
from data.historical_analysis import apply_inferred_price_adjustments, analyze_history_horizons
from data.chart_reports import generate_chart_pack, recover_missing_chart_histories
from data.investor_presentation import generate_investor_pack


MIN_HISTORY = 60
BENCHMARK_INSTRUMENTS = {
    "tedpix": "32097828820363860",
    "equal_weighted": "67130298613737946",
}
SCAN_WORKERS = 1  # Keep pandas/numpy analysis single-threaded until native crash is isolated.
TOP_N = 20
COMMON_STOCK_YVAL = 300
RIGHTS_YVAL = 301
FACILITY_RIGHT_YVAL = 302
FUND_UNIT_YVAL = None  # yVal=303 is not a fund type; live audit showed ordinary listed companies.
REPORT_DIR = Path("reports")


# Explicitly confirmed TAL symbols are excluded from common-stock scoring.
# This is a narrow symbol-level override, not a rule that classifies every suffix-3 ticker.
CONFIRMED_TAL_SYMBOLS = {"کاذر3"}


def _normalize_ticker(value) -> str:
    text = str(value or "").strip().replace("ي", "ی").replace("ك", "ک")
    text = "".join(text.split())
    return text.translate(str.maketrans({
        "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4",
        "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
        "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
        "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
    }))


def split_tal_instruments(instruments: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Separate explicitly confirmed TAL symbols; suffix-3 alone remains only a review hint."""
    if instruments is None or instruments.empty or "symbol" not in instruments.columns:
        empty = instruments.iloc[0:0].copy() if isinstance(instruments, pd.DataFrame) else pd.DataFrame()
        return (instruments.copy() if isinstance(instruments, pd.DataFrame) else pd.DataFrame(), empty)
    normalized = instruments["symbol"].map(_normalize_ticker)
    tal_mask = normalized.isin(CONFIRMED_TAL_SYMBOLS)
    regular = instruments.loc[~tal_mask].copy()
    tal = instruments.loc[tal_mask].copy()
    if not tal.empty:
        tal["tal_classification_source"] = "user_confirmed_symbol_override"
    return regular, tal


def count_instrument_universes(instruments: pd.DataFrame) -> dict:
    """Count instrument families and market metadata without suffix-based exclusion."""
    yval = pd.to_numeric(instruments["yVal"], errors="coerce")
    common_mask = yval == COMMON_STOCK_YVAL
    symbols = (
        instruments["symbol"].fillna("").astype(str).str.strip()
        if "symbol" in instruments.columns
        else pd.Series("", index=instruments.index, dtype="object")
    )
    suffix3_mask = symbols.str[-1].isin(["3", "۳", "٣"])
    confirmed_tal_mask = symbols.map(_normalize_ticker).isin(CONFIRMED_TAL_SYMBOLS)
    def counts_for(column, mask):
        if column not in instruments.columns:
            return {"MISSING_FIELD": int(mask.sum())}
        values = instruments.loc[mask, column].fillna("MISSING").astype(str).str.strip()
        values = values.replace("", "MISSING")
        return {str(k): int(v) for k, v in values.value_counts(dropna=False).sort_index().items()}
    return {
        "common_stocks": int(common_mask.sum()),
        "scored_common_stocks_after_confirmed_tal_exclusion": int((common_mask & ~confirmed_tal_mask).sum()),
        "common_stocks_without_suffix3": int((common_mask & ~suffix3_mask).sum()),
        "suffix3_candidates_observed": int((common_mask & suffix3_mask).sum()),
        "suffix3_candidates_retained": int((common_mask & suffix3_mask & ~confirmed_tal_mask).sum()),
        "confirmed_tal_excluded": int((common_mask & confirmed_tal_mask).sum()),
        "common_stock_flow_counts": counts_for("flow", common_mask),
        "common_stock_board_code_counts": counts_for("cgrValCot", common_mask),
        "rights": int((yval == RIGHTS_YVAL).sum()),
        "facility_rights": int((yval == FACILITY_RIGHT_YVAL).sum()),
        "fund_units": 0,
        "fund_identification_status": "unverified_no_trusted_yval_code",
        "unclassified_yval303_instruments": int((yval == 303).sum()),
        "other_instruments": int((~yval.isin([
            COMMON_STOCK_YVAL, RIGHTS_YVAL, FACILITY_RIGHT_YVAL, FUND_UNIT_YVAL
        ])).sum()),
    }

def prepare_valid_history(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Audit, deduplicate, and retain usable daily OHLCV rows."""
    audit = check_history(raw)
    history = prepare_history(raw)
    if history.empty:
        return history, audit

    numeric = ["close", "last", "high", "low", "volume"]
    for column in numeric:
        history[column] = pd.to_numeric(history[column], errors="coerce")

    # TSETMC pClosing is the official closing-price field. It can differ
    # from the intraday traded high/low range (for example due to closing
    # auction/price-calculation semantics), so do not discard a whole session
    # solely because pClosing lies outside priceMin/priceMax. Keep the
    # diagnostic count from check_history, but validate last against the range.
    valid = (
        history["date"].notna()
        & (history["date"] > 0)
        & history[numeric].notna().all(axis=1)
        & (history[numeric] > 0).all(axis=1)
        & (history["high"] >= history["low"])
        & (history["last"] >= history["low"])
        & (history["last"] <= history["high"])
    )
    cleaned = history.loc[valid].copy().reset_index(drop=True)
    active_rows = int((history["volume"] > 0).sum())
    usable_ratio = len(cleaned) / active_rows if active_rows else 0.0
    audit["active_volume_records"] = active_rows
    audit["history_usable_ratio"] = round(usable_ratio, 4)
    audit["history_quality_status"] = (
        "verified" if len(cleaned) >= 120 and usable_ratio >= 0.80
        else "insufficient"
    )
    audit["usable_records"] = len(cleaned)
    audit["excluded_records_after_validation"] = len(history) - len(cleaned)
    return cleaned, audit


def build_trade_plan(indicators: pd.DataFrame, lookback_sessions: int = 20) -> dict | None:
    """Build conditional pullback/breakout plans using a selectable S/R lookback.

    The default 20-session plan supports short-term execution. A 120-session
    plan provides a separate medium-term reference; neither is an order.
    """
    try:
        lookback_sessions = int(lookback_sessions)
    except (TypeError, ValueError):
        return None
    if lookback_sessions < 10 or indicators is None or len(indicators) < lookback_sessions + 1:
        return None
    latest = indicators.iloc[-1]
    prior = indicators.iloc[-lookback_sessions-1:-1]
    close = pd.to_numeric(pd.Series([latest.get("close")]), errors="coerce").iloc[0]
    atr = pd.to_numeric(pd.Series([latest.get("ATR_14")]), errors="coerce").iloc[0]
    lows = pd.to_numeric(prior.get("low"), errors="coerce")
    highs = pd.to_numeric(prior.get("high"), errors="coerce")
    if pd.isna(close) or pd.isna(atr) or close <= 0 or atr <= 0 or lows.isna().any() or highs.isna().any():
        return None
    support, resistance = float(lows.min()), float(highs.max())
    if support <= 0 or resistance <= support:
        return None

    legacy_stop = min(support - 0.5 * float(atr), float(close) - 1.5 * float(atr))
    legacy_risk = float(close) - legacy_stop
    if legacy_risk <= 0:
        return None

    support_distance_atr = (float(close) - support) / float(atr)
    pullback_available = 0 <= support_distance_atr <= 2.0
    pullback_low = max(support, float(close) - 1.5 * float(atr)) if pullback_available else None
    pullback_high = min(float(close), support + 0.5 * float(atr)) if pullback_available else None
    if pullback_low is not None and pullback_low > pullback_high:
        pullback_available = False
        pullback_low = pullback_high = None

    pullback_stop = min(support - 0.5 * float(atr), pullback_low - 1.2 * float(atr)) if pullback_available else None
    pullback_mid = (pullback_low + pullback_high) / 2 if pullback_available else None
    pullback_risk = pullback_mid - pullback_stop if pullback_available else None
    p_t1 = pullback_mid + 2 * pullback_risk if pullback_available else None
    p_t2 = pullback_mid + 3 * pullback_risk if pullback_available else None
    p_t3 = pullback_mid + 4 * pullback_risk if pullback_available else None

    breakout_trigger = resistance + 0.2 * float(atr)
    breakout_retest_low = resistance - 0.15 * float(atr)
    breakout_retest_high = resistance + 0.35 * float(atr)
    breakout_stop = resistance - 0.8 * float(atr)
    breakout_risk = breakout_trigger - breakout_stop
    b_t1, b_t2 = breakout_trigger + 2 * breakout_risk, breakout_trigger + 3 * breakout_risk
    b_t3 = breakout_trigger + 4 * breakout_risk
    exit_buffer = 0.2 * float(atr)

    return {
        "entry_reference": round(float(close), 4),
        "lookback_sessions": lookback_sessions,
        f"support_{lookback_sessions}": round(support, 4),
        f"resistance_{lookback_sessions}": round(resistance, 4),
        "support_20": round(support, 4) if lookback_sessions == 20 else None,
        "resistance_20": round(resistance, 4) if lookback_sessions == 20 else None,
        "stop_loss_reference": round(legacy_stop, 4),
        "target_1_2R": round(float(close) + 2 * legacy_risk, 4),
        "target_2_3R": round(float(close) + 3 * legacy_risk, 4),
        "target_3_4R": round(float(close) + 4 * legacy_risk, 4),
        "reward_risk_target_3": 4.0,
        "exit_management": {
            "target_1": {"price": round(float(close) + 2 * legacy_risk, 4), "position_pct": 40},
            "target_2": {"price": round(float(close) + 3 * legacy_risk, 4), "position_pct": 30},
            "target_3": {"price": round(float(close) + 4 * legacy_risk, 4), "position_pct": 30},
            "after_target_1": "raise_stop_to_entry_after_partial_fill",
            "after_target_2": "trail_remaining_position_by_2_ATR_or_last_confirmed_swing_low",
            "execution_note": "Illustrative staged plan; adjust for liquidity, price limits and actual fills.",
        },
        "risk_per_share": round(legacy_risk, 4),
        "legacy_reward_risk_target_1": round((float(close) + 2 * legacy_risk - float(close)) / legacy_risk, 4),
        "legacy_reward_risk_target_2": round((float(close) + 3 * legacy_risk - float(close)) / legacy_risk, 4),
        "distance_to_resistance_pct": round((resistance / float(close) - 1) * 100, 2),
        "atr_14": round(float(atr), 4),
        "pullback_entry_status": "available" if pullback_available else "wait_for_deeper_pullback",
        "pullback_entry_low": round(pullback_low, 4) if pullback_available else None,
        "pullback_entry_high": round(pullback_high, 4) if pullback_available else None,
        "pullback_stop_loss": round(pullback_stop, 4) if pullback_available else None,
        "pullback_target_1": round(p_t1, 4) if pullback_available else None,
        "pullback_target_1_zone_low": round(p_t1 - exit_buffer, 4) if pullback_available else None,
        "pullback_target_1_zone_high": round(p_t1 + exit_buffer, 4) if pullback_available else None,
        "pullback_target_2": round(p_t2, 4) if pullback_available else None,
        "pullback_target_3": round(p_t3, 4) if pullback_available else None,
        "pullback_reward_risk_target_3": 4.0 if pullback_available else None,
        "pullback_target_2_zone_low": round(p_t2 - exit_buffer, 4) if pullback_available else None,
        "pullback_target_2_zone_high": round(p_t2 + exit_buffer, 4) if pullback_available else None,
        "pullback_risk_per_share": round(pullback_risk, 4) if pullback_available else None,
        "pullback_reward_risk_target_1": round((p_t1 - pullback_mid) / pullback_risk, 4) if pullback_available else None,
        "pullback_reward_risk_target_2": round((p_t2 - pullback_mid) / pullback_risk, 4) if pullback_available else None,
        "breakout_risk_per_share": round(breakout_risk, 4),
        "breakout_reward_risk_target_1": round((b_t1 - breakout_trigger) / breakout_risk, 4),
        "breakout_reward_risk_target_2": round((b_t2 - breakout_trigger) / breakout_risk, 4),
        "breakout_status": "confirmed_close_required" if float(close) <= resistance else "close_above_resistance_needs_retest",
        "breakout_trigger": round(breakout_trigger, 4),
        "breakout_retest_zone_low": round(breakout_retest_low, 4),
        "breakout_retest_zone_high": round(breakout_retest_high, 4),
        "breakout_stop_loss": round(breakout_stop, 4),
        "breakout_target_1": round(b_t1, 4),
        "breakout_target_1_zone_low": round(b_t1 - exit_buffer, 4),
        "breakout_target_1_zone_high": round(b_t1 + exit_buffer, 4),
        "breakout_target_2": round(b_t2, 4),
        "breakout_target_3": round(b_t3, 4),
        "breakout_reward_risk_target_3": 4.0,
        "breakout_target_2_zone_low": round(b_t2 - exit_buffer, 4),
        "breakout_target_2_zone_high": round(b_t2 + exit_buffer, 4),
        "method": f"prior_{lookback_sessions}_session_support_resistance_atr14_zones_v2",
        "disclaimer": "Conditional chart references; confirm regular trades, cancellation audit, liquidity and market regime.",
    }


def _market_quote_freshness(source_trade_time, snapshot_at_utc: str, max_age_seconds: int = 300) -> dict:
    """Verify source trade time when TSETMC provides a parseable HHMM[SS] value."""
    raw = str(source_trade_time or "").strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) not in (4, 6):
        return {"status": "unverified", "age_seconds": None, "max_age_seconds": max_age_seconds}
    try:
        hour, minute = int(digits[:2]), int(digits[2:4])
        second = int(digits[4:6]) if len(digits) == 6 else 0
        if hour > 23 or minute > 59 or second > 59:
            raise ValueError("invalid market time")
        snapshot = datetime.fromisoformat(snapshot_at_utc.replace("Z", "+00:00"))
        local_snapshot = snapshot.astimezone(ZoneInfo("Asia/Tehran"))
        trade_time = local_snapshot.replace(hour=hour, minute=minute, second=second, microsecond=0)
        age = (local_snapshot - trade_time).total_seconds()
        if age < -120:
            trade_time -= pd.Timedelta(days=1)
            age = (local_snapshot - trade_time).total_seconds()
        if age < 0:
            return {"status": "unverified", "age_seconds": None, "max_age_seconds": max_age_seconds}
        return {
            "status": "fresh" if age <= max_age_seconds else "stale",
            "age_seconds": int(age),
            "max_age_seconds": max_age_seconds,
        }
    except Exception:
        return {"status": "unverified", "age_seconds": None, "max_age_seconds": max_age_seconds}


def attach_live_market_quote(result: dict, quote: dict | None, snapshot_at_utc: str) -> dict:
    """Attach an independently sourced live quote without changing daily indicators or scores."""
    def number(value):
        try:
            parsed = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
            return float(parsed) if pd.notna(parsed) else None
        except Exception:
            return None

    if not isinstance(quote, dict):
        result["live_quote"] = {"status": "unavailable", "reason": "No matching Market Watch row."}
        result["live_execution_status"] = "unavailable_no_live_quote"
        return result

    last_price = number(quote.get("last"))
    # Treat a numeric zero from TSETMC as a missing last-trade quote, not a price.
    if last_price is not None and last_price <= 0:
        last_price = None
    closing_price = number(quote.get("close"))
    open_price = number(quote.get("open_price"))
    previous_close = number(quote.get("previous_close"))
    volume = number(quote.get("volume"))
    trade_count = number(quote.get("trades"))
    price_status = str(quote.get("marketwatch_price_status", "unknown"))
    if price_status != "valid" or last_price is None or last_price <= 0:
        # After the closing auction, TSETMC may retain the official close while
        # pDrCotVal is zero. Preserve that distinction, but never treat the
        # official close as an executable live quote.
        if closing_price is not None and closing_price > 0 and trade_count is not None and trade_count > 0:
            quote_status = "official_close_only"
        else:
            quote_status = "incomplete_or_invalid"
    elif trade_count is not None and trade_count > 0:
        quote_status = "traded_today"
    elif trade_count == 0:
        quote_status = "no_trade_today"
    else:
        quote_status = "trade_activity_unknown"

    source_trade_time = quote.get("hEven") or quote.get("lastHEven")
    freshness = _market_quote_freshness(source_trade_time, snapshot_at_utc)
    live = {
        "status": quote_status,
        "source": "TSETMC_ClosingPrice_GetMarketWatch",
        "snapshot_received_at_utc": snapshot_at_utc,
        "source_trade_time": source_trade_time,
        "freshness": freshness,
        "last_trade_price": last_price,
        "official_closing_price": closing_price,
        "opening_price": open_price,
        "previous_closing_price": previous_close,
        "volume": volume,
        "trade_count": int(trade_count) if trade_count is not None else None,
        "instrument_code": str(quote.get("ins_code", result.get("ins_code", ""))),
        "price_basis_note": "last_trade_price is pDrCotVal/pl; official_closing_price is pcl/pc; pf is opening price.",
    }
    result["live_quote"] = live

    plan = result.get("trade_plan")
    if quote_status == "official_close_only":
        execution_status = "not_executable_official_close_only"
    elif quote_status != "traded_today":
        execution_status = (
            "unavailable_invalid_live_price" if quote_status == "incomplete_or_invalid"
            else "not_executable_no_confirmed_trade_today"
        )
    elif not isinstance(plan, dict):
        execution_status = "live_price_available_no_valid_trade_plan"
    else:
        current = last_price
        pullback_low = number(plan.get("pullback_entry_low"))
        pullback_high = number(plan.get("pullback_entry_high"))
        breakout_trigger = number(plan.get("breakout_trigger"))
        if breakout_trigger is not None and current >= breakout_trigger:
            execution_status = "breakout_trigger_reached_wait_for_retest"
        elif (
            plan.get("pullback_entry_status") == "available"
            and pullback_low is not None and pullback_high is not None
            and pullback_low <= current <= pullback_high
        ):
            execution_status = "inside_pullback_entry_zone_review_order_book"
        elif pullback_high is not None and current > pullback_high:
            execution_status = "above_pullback_zone_do_not_chase"
        elif pullback_low is not None and current < pullback_low:
            execution_status = "below_pullback_zone_reassess_support"
        else:
            execution_status = "wait_for_defined_entry_zone"
    if quote_status == "traded_today" and freshness["status"] != "fresh":
        execution_status = (
            "stale_live_quote_do_not_enter" if freshness["status"] == "stale"
            else "quote_freshness_unverified_do_not_enter"
        )
    result["live_execution_status"] = execution_status
    return result


def _memory_snapshot_mb() -> dict:
    """Return best-effort Linux process and host memory metrics for CI diagnostics."""
    snapshot = {}
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith(("VmRSS:", "VmHWM:")):
                    key, value = line.split(":", 1)
                    snapshot[key.lower() + "_mb"] = round(int(value.strip().split()[0]) / 1024, 1)
    except (OSError, ValueError, IndexError):
        pass
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    snapshot["host_mem_available_mb"] = round(int(line.split()[1]) / 1024, 1)
                    break
    except (OSError, ValueError, IndexError):
        pass
    return snapshot


def _symbol_stage(symbol: str, stage: str) -> None:
    """Emit a flushed breadcrumb and memory snapshot to identify native-crash location."""
    memory = _memory_snapshot_mb()
    print(
        f"SYMBOL_STAGE: {symbol} | {stage} | "
        f"{datetime.now(timezone.utc).isoformat()} | "
        f"memory={json.dumps(memory, ensure_ascii=False)}",
        flush=True,
    )


def analyze_symbol(symbol_row: pd.Series, benchmark_histories: dict | None = None, corporate_action_events: dict | None = None) -> dict:
    """Fetch and score one symbol. Errors are returned as structured results."""
    symbol = str(symbol_row.get("symbol", "")).strip()
    ins_code = str(symbol_row.get("ins_code", "")).strip()
    result = {
        "symbol": symbol or ins_code,
        "ins_code": ins_code,
        "industry_code": str(symbol_row.get("csv", "")).strip(),
        "score": None,
        "rating": "error",
        "date": None,
        "close": None,
        "points": None,
        "available_points": None,
        "reasons": [],
        "error": None,
        "_indicators": None,
        "volume_audit_status": "deferred_by_project_scope",
        "volume_audit": None,
        "volume_rule_included": None,
        "block_trade_status": "not_assessed",
        "corporate_actions_status": "not_verified",
        "price_patterns": None,
        "price_action": None,
        "fibonacci": None,
        "divergences": None,
        "advanced_analysis": None,
        "fundamental_analysis": {"status": "awaiting_verified_codal_statements", "score": None},
        "money_flow": {"status": "not_checked"},
    }
    try:
        _symbol_stage(symbol, "history_fetch_start")
        raw = get_daily_history(ins_code, pause=0, preserve_invalid=True)
        _symbol_stage(symbol, "history_prepare_start")
        history, audit = prepare_valid_history(raw)
        symbol_events = corporate_action_events if isinstance(corporate_action_events, dict) else {}
        history, adjustment_audit = apply_inferred_price_adjustments(history, symbol_events)
        result["history_records"] = len(history)
        result["history_quality_status"] = audit.get("history_quality_status", "insufficient")
        result["audit"] = audit
        result["adjustment_audit"] = adjustment_audit
        result["corporate_actions_status"] = adjustment_audit.get("status", "unverified")
        result["history_horizons"] = analyze_history_horizons(history, adjustment_status=adjustment_audit.get("status", "unverified"))

        if len(history) < MIN_HISTORY:
            result["rating"] = "insufficient_history"
            result["error"] = (
                f"Only {len(history)} usable daily records; "
                f"{MIN_HISTORY} required."
            )
            return result

        _symbol_stage(symbol, "indicators_start")
        indicators = add_volume_average(calculate_indicators(history))
        result["_indicators"] = indicators
        _symbol_stage(symbol, "patterns_start")
        # Independent pattern layers are reported as evidence; they do not yet
        # alter the technical score until a walk-forward backtest validates weights.
        result["price_patterns"] = analyze_price_patterns(history)
        _symbol_stage(symbol, "price_action_start")
        result["price_action"] = analyze_price_action(history)
        _symbol_stage(symbol, "fibonacci_start")
        result["fibonacci"] = analyze_fibonacci(history)
        _symbol_stage(symbol, "divergences_start")
        result["divergences"] = analyze_divergences(history, indicators)
        _symbol_stage(symbol, "advanced_analysis_start")
        result["advanced_analysis"] = {
            "multi_timeframe": multi_timeframe_trend(history),
            "volume_profile": volume_profile(history),
            "risk": risk_diagnostics(history),
            "relative_strength": {
                "status": "ok" if benchmark_histories else "benchmark_unavailable",
                "benchmarks": {
                    name: relative_strength(history, benchmark_histories.get(name))
                    for name in BENCHMARK_INSTRUMENTS
                } if benchmark_histories else {},
            },
        }
        _symbol_stage(symbol, "scoring_start")
        # Trade-row reconciliation is deferred; do not score volume expansion
        # until cancellation-aware validation is implemented.
        signal = score_latest_signal(indicators, excluded_rules={"volume_expansion"})
        latest = indicators.iloc[-1]
        plan = build_trade_plan(indicators, lookback_sessions=20)
        horizon_plans = {
            "short_term_1_2w": plan,
            "medium_term_3_6m": build_trade_plan(indicators, lookback_sessions=120),
        }
        _symbol_stage(symbol, "analysis_complete")

        result.update({
            "date": int(latest["date"]),
            "close": float(latest["close"]),
            "score": signal["score"],
            "signal_quality_score": signal["signal_quality_score"],
            "signal_quality_label": signal["signal_quality_label"],
            "breakout_status": signal["breakout_status"],
            "rating": signal["rating"],
            "points": signal["points"],
            "available_points": signal["available_points"],
            "family_scores": signal["family_scores"],
            "technical_components": signal["components"],
            "reasons": signal["reasons"],
            "unavailable": signal["unavailable"],
            "trade_plan": plan,
            "trade_plan_by_horizon": horizon_plans,
        })
        if not signal["ready"]:
            result["error"] = "Insufficient indicator coverage for a reliable score."
        elif plan is None:
            result["plan_note"] = "Not enough valid ATR/support data for levels."
        return result
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        print(
            f"SYMBOL_ANALYSIS_ERROR: {symbol or ins_code} | "
            f"{type(exc).__name__}: {exc} | "
            f"memory={json.dumps(_memory_snapshot_mb(), ensure_ascii=False)}",
            flush=True,
        )
        return result



def validate_trade_volume(result: dict) -> dict:
    """Verify shortlist volume using raw per-instrument TSETMC trade rows.

    Only explicitly valid, non-duplicate rows are counted. Canceled and
    unknown-status rows remain separately visible. Block instruments are
    never inferred or merged into the regular instrument's volume.
    """
    indicators = result.get("_indicators")
    if indicators is None or indicators.empty:
        result["volume_audit_status"] = "unavailable"
        result["volume_rule_included"] = False
        return result

    latest = indicators.iloc[-1]
    date = int(latest["date"])
    daily_volume = float(latest["volume"])
    try:
        rows = get_trade_history(result["ins_code"], date, mode="false")
        enriched, audit = audit_trade_history(rows, daily_volume=daily_volume)
        valid_volume = float(audit["valid_volume_after_dedup_and_cancellation"])
        matches = (
            audit["volume_complete"]
            and abs(valid_volume - daily_volume) <= max(1.0, abs(daily_volume) * 1e-6)
        )
        trusted = bool(matches)
        result["volume_audit"] = {
            "date": date,
            "source_rows": audit["source_rows"],
            "valid_rows": audit["valid_rows"],
            "canceled_rows": audit["canceled_rows"],
            "unknown_status_rows": audit["unknown_status_rows"],
            "exact_duplicate_rows": audit["exact_duplicate_rows"],
            "ntran_collision_groups": audit["ntran_collision_groups"],
            "invalid_volume_rows": audit["invalid_volume_rows"],
            "raw_volume_all_statuses": audit["raw_volume_all_statuses"],
            "valid_volume": valid_volume,
            "canceled_volume": audit["status_volume_sums"]["canceled"],
            "unknown_volume": audit["status_volume_sums"]["unknown"],
            "daily_volume": daily_volume,
            "difference": valid_volume - daily_volume,
            "volume_complete": audit["volume_complete"],
            "valid_volume_matches_daily": bool(matches),
        }
        result["volume_audit_status"] = "verified" if trusted else "unverified"
    except Exception as exc:
        trusted = False
        result["volume_audit_status"] = "unavailable"
        result["volume_audit"] = {
            "date": date,
            "error": f"{type(exc).__name__}: {exc}",
        }

    result["volume_rule_included"] = bool(trusted)
    # Recalculate in both directions: the initial symbol scan conservatively
    # excludes volume expansion; restore it only after complete trade-row
    # reconciliation, otherwise keep it excluded.
    signal = score_latest_signal(
        indicators,
        excluded_rules=set() if trusted else {"volume_expansion"},
    )
    result.update({
        "score": signal["score"],
        "signal_quality_score": signal["signal_quality_score"],
        "signal_quality_label": signal["signal_quality_label"],
        "signal_quality_calibration": signal["signal_quality_calibration"],
        "signal_quality_method": signal["signal_quality_method"],
        "breakout_status": signal["breakout_status"],
        "rating": signal["rating"],
        "points": signal["points"],
        "available_points": signal["available_points"],
        "family_scores": signal["family_scores"],
        "technical_components": signal["components"],
        "reasons": signal["reasons"],
        "unavailable": signal["unavailable"],
    })
    if not signal["ready"]:
        result["error"] = "Insufficient indicator coverage after volume audit."
    return result


def analyze_fund_symbol(symbol_row: pd.Series) -> dict:
    """Fetch and score one fund unit using the separate fund-specific model."""
    symbol = str(symbol_row.get("symbol", "")).strip()
    ins_code = str(symbol_row.get("ins_code", "")).strip()
    result = {"symbol": symbol or ins_code, "ins_code": ins_code,
              "score": None, "rating": "error", "error": None}
    for key in ("fund_name", "fund_category", "fund_type_code", "registration_number", "fund_source"):
        value = symbol_row.get(key)
        if value is not None and not (isinstance(value, float) and pd.isna(value)):
            result[key] = value
    try:
        raw = get_daily_history(ins_code, pause=0, preserve_invalid=True)
        metrics = score_fund_history(raw)
        result["history_horizons"] = analyze_history_horizons(raw, adjustment_status="fund_history_adjustment_not_verified")
        result.update(metrics)
        valid_dates = pd.to_numeric(raw["date"], errors="coerce").dropna() if not raw.empty else pd.Series(dtype=float)
        valid_closes = pd.to_numeric(raw["close"], errors="coerce").dropna() if not raw.empty else pd.Series(dtype=float)
        result["date"] = int(valid_dates.max()) if not valid_dates.empty else None
        result["close"] = float(valid_closes.iloc[-1]) if not valid_closes.empty else None
        if not metrics.get("ready"):
            result["error"] = metrics.get("reason", "Fund history is not sufficient.")
        return result
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result


def _build_multi_horizon_rows(frame: pd.DataFrame, instrument_type: str) -> list[dict]:
    """Flatten rolling horizon diagnostics and long regression channels for CSV."""
    rows = []
    if frame is None or frame.empty:
        return rows
    for _, item in frame.iterrows():
        report = item.get("history_horizons")
        if not isinstance(report, dict):
            continue
        base = {
            "instrument_type": instrument_type,
            "symbol": str(item.get("symbol", "")),
            "ins_code": str(item.get("ins_code", "")),
            "latest_date": report.get("latest_date", item.get("date")),
            "oldest_date": report.get("oldest_date"),
            "calendar_years_available": report.get("calendar_years_available"),
            "adjustment_status": report.get("adjustment_status", item.get("corporate_actions_status", "not_verified")),
        }
        for horizon, metrics in (report.get("horizons") or {}).items():
            rows.append({
                **base, "view_type": "rolling_horizon", "horizon": horizon,
                **(metrics if isinstance(metrics, dict) else {}),
            })
        for horizon, metrics in (report.get("channels") or {}).items():
            rows.append({
                **base, "view_type": "regression_channel", "horizon": horizon,
                **(metrics if isinstance(metrics, dict) else {}),
            })
    return rows


def _write_fund_reports(frame: pd.DataFrame) -> dict:
    """Write fund-only ranking artifacts, never mixing funds with stocks."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    scored = frame[frame["ready"].fillna(False) & frame["score"].notna()].copy() if not frame.empty else frame.copy()
    if not scored.empty:
        scored = scored.sort_values(["score", "median_turnover_20d"], ascending=[False, False])
    display = scored.head(TOP_N).copy()
    csv_path = REPORT_DIR / "fund_candidates.csv"
    display.to_csv(csv_path, index=False, encoding="utf-8-sig")
    horizon_csv_path = REPORT_DIR / "fund_multi_horizon_diagnostics.csv"
    pd.DataFrame(_build_multi_horizon_rows(display, "fund")).to_csv(
        horizon_csv_path, index=False, encoding="utf-8-sig"
    )
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "fund_units_scanned": int(len(frame)),
        "funds_scored": int(len(scored)),
        "strong_funds": int((scored["rating"] == "strong").sum()) if not scored.empty else 0,
        "watch_funds": int((scored["rating"] == "watch").sum()) if not scored.empty else 0,
        "insufficient_data": int((frame["rating"] == "insufficient_data").sum()) if not frame.empty else 0,
        "errors": int(frame["error"].notna().sum()) if not frame.empty else 0,
        "top_n": int(len(display)),
        "nav_status": "not_included_no_verified_nav_feed",
        "multi_horizon_diagnostics_csv": str(horizon_csv_path),
        "notes": [
            "This is a fund-only ranking and is not mixed with common-stock technical scores.",
            "NAV premium/discount is not included because no verified NAV feed is connected.",
            "Scores are screening metrics, not buy recommendations."
        ],
    }
    summary["candidates"] = []
    for _, row in display.iterrows():
        item = {}
        for key in ("symbol", "ins_code", "fund_name", "fund_category", "fund_type_code", "registration_number", "score", "rating", "date", "close",
                    "return_20d_pct", "return_60d_pct",
                    "annualized_volatility_pct", "max_drawdown_60d_pct",
                    "median_turnover_20d", "components", "history_horizons"):
            value = row.get(key)
            if value is not None and not (isinstance(value, float) and pd.isna(value)):
                item[key] = value
        summary["candidates"].append(item)
    json_path = REPORT_DIR / "fund_summary.json"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"csv": str(csv_path), "json": str(json_path),
            "multi_horizon_csv": str(horizon_csv_path), "summary": summary}


def scan_fund_universe(funds: pd.DataFrame) -> pd.DataFrame:
    """Scan verified TSETMC Fund API records independently with bounded requests."""
    if funds.empty:
        return pd.DataFrame(columns=["symbol", "ins_code", "ready", "score", "rating", "error"])
    results = []
    total = len(funds)
    print(f"Fetching fund histories with {SCAN_WORKERS} bounded workers...", flush=True)
    with ThreadPoolExecutor(max_workers=SCAN_WORKERS) as executor:
        future_map = {
            executor.submit(analyze_fund_symbol, row.copy()): str(row.get("symbol", ""))
            for _, row in funds.iterrows()
        }
        pending = set(future_map)
        completed = 0
        while pending:
            done, pending = wait(pending, timeout=30, return_when=FIRST_COMPLETED)
            if not done:
                _write_scan_progress(
                    "fund_history_scan_waiting",
                    completed=completed, total=total, pending=len(pending),
                    pending_symbols=sorted(future_map[item] for item in pending)[:20],
                )
                print(f"FUND_HEARTBEAT: completed={completed}/{total} pending={len(pending)}", flush=True)
                continue
            for future in done:
                try:
                    results.append(future.result())
                except Exception as exc:
                    results.append({"symbol": future_map[future] or "unknown", "ins_code": "",
                                    "ready": False, "score": None, "rating": "error",
                                    "error": f"{type(exc).__name__}: {exc}"})
                completed += 1
            if completed % 5 == 0 or completed == total:
                partial_funds = pd.DataFrame(results)
                _write_fund_reports(partial_funds)
                _write_scan_progress(
                    "fund_history_scan",
                    completed=completed, total=total,
                    pending=len(pending),
                    scored=int(partial_funds["score"].notna().sum()),
                )
                print(f"Fund progress: {completed}/{total}; pending={len(pending)}; partial reports saved", flush=True)
    return pd.DataFrame(results)

def _write_reports(frame: pd.DataFrame, scored: pd.DataFrame, universe_counts: dict | None = None, market_context: dict | None = None) -> dict:
    """Write top-candidate CSV and a compact JSON summary for Actions artifacts."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    # Keep an untouched copy for JSON: the CSV view below stringifies
    # list/dict columns, which must not erase structured report fields.
    summary_display = scored.copy()
    if not summary_display.empty:
        for column in ("score", "composite_score", "composite_coverage_pct", "available_points", "median_turnover_20d"):
            if column not in summary_display.columns:
                summary_display[column] = np.nan
            summary_display[column] = pd.to_numeric(summary_display[column], errors="coerce")
        summary_display["_ranking_score"] = summary_display["composite_score"].fillna(summary_display["score"])
        sort_columns = ["_ranking_score", "composite_coverage_pct", "available_points", "median_turnover_20d"]
        summary_display = summary_display.sort_values(sort_columns, ascending=[False] * len(sort_columns), kind="stable").head(TOP_N).copy()
        summary_display.insert(0, "rank", range(1, len(summary_display) + 1))
    display = summary_display.copy()

    if not display.empty:
        display["reasons"] = display["reasons"].apply(
            lambda values: " | ".join(values) if isinstance(values, list) else ""
        )
        display["trade_plan"] = display["trade_plan"].apply(
            lambda value: json.dumps(value, ensure_ascii=False)
            if isinstance(value, dict) else ""
        )
        for pattern_column in ("price_patterns", "price_action", "fibonacci", "divergences", "advanced_analysis", "fundamental_analysis", "money_flow", "codal", "live_quote", "history_horizons", "adjustment_audit", "audit", "trade_plan_by_horizon"):
            if pattern_column in display:
                display[pattern_column] = display[pattern_column].apply(
                    lambda value: json.dumps(value, ensure_ascii=False)
                    if isinstance(value, dict) else ""
                )
    csv_path = REPORT_DIR / "top_candidates.csv"
    display.to_csv(csv_path, index=False, encoding="utf-8-sig")
    horizon_csv_path = REPORT_DIR / "stock_multi_horizon_diagnostics.csv"
    pd.DataFrame(_build_multi_horizon_rows(summary_display, "stock")).to_csv(
        horizon_csv_path, index=False, encoding="utf-8-sig"
    )

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "market_instruments": int(len(frame)),
        "instrument_universes": universe_counts or {"common_stocks": int(len(frame))},
        "scored_symbols": int(len(scored)),
        "strong_symbols": int((scored["rating"] == "strong").sum()) if not scored.empty else 0,
        "watch_symbols": int((scored["rating"] == "watch").sum()) if not scored.empty else 0,
        "insufficient_history": int((frame["rating"] == "insufficient_history").sum()),
        "errors": int((frame["rating"] == "error").sum()),
        "top_n": int(min(TOP_N, len(display))),
        "multi_horizon_diagnostics_csv": str(horizon_csv_path),
        "candidates": [],
        "market_context": market_context or {"status": "not_available"},
        "notes": [
            "Scores are based on validated daily closing history.",
            "Entry, support, resistance, stop and targets are mechanical references, not orders.",
            "The volume-expansion rule is retained only when raw trade rows are complete and valid volume reconciles with daily history.",
            "Canceled and unknown-status trades are disclosed separately; block instruments are never merged into regular-symbol volume.",
            "Elliott/classical patterns and price-action structures are heuristic evidence only and do not alter the base score pending walk-forward validation.",
            "Fundamental scoring is withheld until comparable Codal statement periods, units, currency and consolidation basis are verified.",
            "Market breadth is calculated on common stocks only; funds, rights and derivatives are excluded from that breadth snapshot.",
            "Codal lookup is limited to the top technical shortlist and may be unavailable due to Codal rate limits or network restrictions.",
            "Technical ranking currently runs only on yVal=300 common stocks.",
            "Target funds are sourced from TSETMC Fund/GetFunds types 6 (stock) and 5 (commodity); yVal=303 alone is reported as unclassified and is never treated as a fund identifier.",
        ],
    }
    for _, row in summary_display.iterrows():
        item = {
            "rank": int(row.get("rank", 0)),
            "symbol": str(row["symbol"]),
            "ins_code": str(row.get("ins_code", "")),
            "date": int(row["date"]),
            "close": float(row["close"]),
            "score": float(row["score"]),
            "signal_quality_score": row.get("signal_quality_score"),
            "signal_quality_label": row.get("signal_quality_label", "unavailable"),
            "breakout_status": row.get("breakout_status", "unavailable"),
            "rating": str(row["rating"]),
            "points": int(row["points"]),
            "available_points": int(row["available_points"]),
            "reasons": row["reasons"] if isinstance(row["reasons"], list) else [],
            "trade_plan": row["trade_plan"] if isinstance(row["trade_plan"], dict) else None,
            "trade_plan_by_horizon": row.get("trade_plan_by_horizon") if isinstance(row.get("trade_plan_by_horizon"), dict) else {},
            "volume_audit_status": row.get("volume_audit_status", "not_checked"),
            "volume_audit": row.get("volume_audit"),
            "volume_rule_included": row.get("volume_rule_included"),
            "block_trade_status": row.get("block_trade_status", "not_assessed"),
            "composite_score": row.get("composite_score"),
            "composite_coverage_pct": row.get("composite_coverage_pct"),
            "composite_rating": row.get("composite_rating"),
            "composite_components": row.get("composite_components"),
            "data_integrity": row.get("data_integrity"),
            "corporate_actions_status": row.get("corporate_actions_status", "unverified"),
            "adjustment_audit": row.get("adjustment_audit"),
            "history_quality_audit": row.get("audit"),
            "price_patterns": row.get("price_patterns"),
            "history_horizons": row.get("history_horizons"),
            "price_action": row.get("price_action"),
            "fibonacci": row.get("fibonacci"),
            "divergences": row.get("divergences"),
            "advanced_analysis": row.get("advanced_analysis"),
            "fundamental_analysis": row.get("fundamental_analysis"),
            "money_flow": row.get("money_flow"),
            "codal": row.get("codal"),
            "live_quote": row.get("live_quote"),
            "live_execution_status": row.get("live_execution_status", "unavailable"),
        }
        summary["candidates"].append(item)

    json_path = REPORT_DIR / "scan_summary.json"
    json_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"csv": str(csv_path), "json": str(json_path),
            "multi_horizon_csv": str(horizon_csv_path), "summary": summary}


def _write_scan_progress(stage: str, **details) -> None:
    """Atomically persist a lightweight heartbeat for every long-running stage."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "stage": stage,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "memory": _memory_snapshot_mb(),
        **details,
    }
    target = REPORT_DIR / "scan_progress.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)
    print("SCAN_HEARTBEAT:", json.dumps(payload, ensure_ascii=False), flush=True)


def _prune_indicator_cache(results: list[dict], keep: int = TOP_N) -> tuple[int, int]:
    """Retain indicator frames only for the current top-ranked stock candidates.

    Every result carries a full indicator DataFrame for volume reconciliation
    and chart rendering. Those consumers use only the initial top-N shortlist;
    retaining frames for the entire market needlessly grows memory with each
    processed instrument and can destabilize long scans.
    """
    ranked = []
    pruned = 0
    for index, item in enumerate(results):
        indicators = item.get("_indicators")
        if not isinstance(indicators, pd.DataFrame) or indicators.empty:
            continue
        score = item.get("score")
        if score is None or pd.isna(score):
            item.pop("_indicators", None)
            pruned += 1
            continue
        try:
            ranked.append((
                float(score),
                float(item.get("available_points") or 0),
                index,
            ))
        except (TypeError, ValueError):
            item.pop("_indicators", None)
            pruned += 1

    ranked.sort(reverse=True)
    retained_indices = {index for _, _, index in ranked[:max(0, int(keep))]}
    retained = 0
    for index, item in enumerate(results):
        if "_indicators" not in item:
            continue
        if index in retained_indices:
            retained += 1
        else:
            item.pop("_indicators", None)
            pruned += 1
    return retained, pruned


def _write_stock_checkpoint(results: list[dict], universe_counts: dict) -> None:
    """Persist the best available stock ranking during long market scans."""
    if not results:
        return
    partial = pd.DataFrame(results)
    scored_partial = partial[partial["score"].notna()].sort_values(
        ["score", "available_points"], ascending=[False, False]
    )
    report = _write_reports(partial, scored_partial, universe_counts=universe_counts)
    _write_scan_progress(
        "stock_history_scan",
        processed=len(results),
        scored=int(scored_partial["score"].notna().sum()),
        partial_report=report["csv"],
    )
    print(
        f"Checkpoint saved: {len(results)} stocks processed; "
        f"reports={report['csv']}, {report['json']}",
        flush=True,
    )


def main():
    run_started = time.perf_counter()
    print("TEHRAN STOCK MARKET — TECHNICAL SCREENER", flush=True)
    print("PERFORMANCE: multi-horizon diagnostics use one-pass calculations; no repeated full indicator scoring per lookback.", flush=True)
    print("Signals use validated daily closes; trade levels are reference estimates.", flush=True)
    _write_scan_progress("market_watch_start")
    all_instruments = get_market_watch(instrument_types=None)
    marketwatch_snapshot_at_utc = datetime.now(timezone.utc).isoformat()
    _write_scan_progress("market_watch_complete", instruments=len(all_instruments),
                         snapshot_received_at_utc=marketwatch_snapshot_at_utc)
    if "yVal" not in all_instruments.columns:
        raise ValueError("Instrument type metadata yVal is required to split market universes.")
    universe_counts = count_instrument_universes(all_instruments)
    # Keep every yVal=300 common-stock instrument in the scoring universe.
    # A suffix-3 ticker is only an audit candidate until official market/board
    # metadata proves its classification; it must not be silently excluded.
    common_stock_universe = all_instruments[
        all_instruments["yVal"] == COMMON_STOCK_YVAL
    ].copy().reset_index(drop=True)
    market, tal_market = split_tal_instruments(common_stock_universe)
    market = market.reset_index(drop=True)
    tal_market = tal_market.reset_index(drop=True)

    # Export every suffix-3 candidate with explicit treatment. Only symbols
    # confirmed as TAL are excluded; unknown suffix-3 names remain in the
    # stock screen until official market metadata supports a wider rule.
    suffix3_symbols = common_stock_universe["symbol"].fillna("").astype(str).str.strip()
    suffix3_mask = suffix3_symbols.str[-1].isin(["3", "۳", "٣"])
    suffix3_audit = common_stock_universe.loc[suffix3_mask].copy()
    suffix3_audit["normalized_symbol"] = suffix3_audit["symbol"].map(_normalize_ticker)
    suffix3_audit["scanner_treatment"] = suffix3_audit["normalized_symbol"].map(
        lambda value: "excluded_confirmed_TAL" if value in CONFIRMED_TAL_SYMBOLS
        else "retained_pending_market_metadata"
    )
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    tal_audit_path = REPORT_DIR / "tal_instrument_audit.csv"
    suffix3_audit.to_csv(tal_audit_path, index=False, encoding="utf-8-sig")
    print("TAL/SUFFIX3 AUDIT:", json.dumps({
        "observed_suffix3": len(suffix3_audit),
        "confirmed_tal_excluded": len(tal_market),
        "unverified_suffix3_retained": len(suffix3_audit) - len(tal_market),
        "audit_csv": str(tal_audit_path),
    }, ensure_ascii=False), flush=True)

    funds, fund_universe_filter = build_target_fund_universe(all_instruments)
    universe_counts["verified_fund_api_records"] = int(sum(fund_universe_filter.get("records_by_type", {}).values()))
    universe_counts["verified_target_funds"] = int(len(funds))
    print(f"All typed market-watch instruments received: {len(all_instruments)}")
    print("Instrument universes:", universe_counts)
    print(f"All common stocks queued for technical scoring (suffix-3 candidates retained): {len(market)}")
    print(f"Confirmed TAL instruments excluded from common-stock scoring: {len(tal_market)}")
    print("TARGET FUND API AUDIT:", json.dumps(fund_universe_filter, ensure_ascii=False), flush=True)
    print(f"Verified target funds queued (stock/leveraged/saffron): {len(funds)}")

    # Fetch benchmark histories once per run, not once per stock. Index volume may
    # be zero, so relative-strength validation intentionally uses date and close only.
    benchmark_histories = {}
    benchmark_status = {}
    for benchmark_name, benchmark_code in BENCHMARK_INSTRUMENTS.items():
        print(f"BENCHMARK_START: {benchmark_name}", flush=True)
        try:
            benchmark_raw = get_daily_history(benchmark_code, pause=0, preserve_invalid=True)
            if not benchmark_raw.empty and {"date", "close"}.issubset(benchmark_raw.columns):
                benchmark_frame = benchmark_raw[["date", "close"]].copy()
                benchmark_frame["date"] = pd.to_numeric(benchmark_frame["date"], errors="coerce")
                benchmark_frame["close"] = pd.to_numeric(benchmark_frame["close"], errors="coerce")
                benchmark_frame = benchmark_frame.dropna().query("date > 0 and close > 0").drop_duplicates("date").sort_values("date")
                if len(benchmark_frame) >= 61:
                    benchmark_frame = benchmark_frame.reset_index(drop=True)
                    benchmark_histories[benchmark_name] = benchmark_frame
                    close_series = benchmark_frame["close"].astype(float)
                    benchmark_status[benchmark_name] = {
                        "status": "available", "records": int(len(benchmark_frame)),
                        "return_20d_pct": round(float((close_series.iloc[-1] / close_series.iloc[-21] - 1) * 100), 3),
                        "return_60d_pct": round(float((close_series.iloc[-1] / close_series.iloc[-61] - 1) * 100), 3),
                        "trend_20d": "positive" if close_series.iloc[-1] > close_series.iloc[-21] else "negative",
                        "trend_60d": "positive" if close_series.iloc[-1] > close_series.iloc[-61] else "negative",
                    }
                else:
                    benchmark_status[benchmark_name] = {"status": "insufficient_history", "records": int(len(benchmark_frame))}
            else:
                benchmark_status[benchmark_name] = {"status": "unavailable", "records": 0}
        except Exception as exc:
            benchmark_status[benchmark_name] = {"status": "unavailable", "error": f"{type(exc).__name__}: {exc}"}
        print(f"BENCHMARK_END: {benchmark_name} | {benchmark_status[benchmark_name].get('status')}", flush=True)
    print("Benchmark history status:", json.dumps(benchmark_status, ensure_ascii=False), flush=True)

    print("CORPORATE_ACTION_FEED_START", flush=True)
    try:
        corporate_action_snapshot = get_corporate_action_events()
        corporate_action_index = corporate_action_snapshot.get("events_by_ins_code", {})
    except Exception as exc:
        corporate_action_snapshot = {
            "status": "unavailable", "events_by_ins_code": {},
            "errors": [f"{type(exc).__name__}: {exc}"],
        }
        corporate_action_index = {}
    print("CORPORATE_ACTION_FEED_END", flush=True)
    print(
        "CORPORATE ACTION FEED:",
        json.dumps({key: value for key, value in corporate_action_snapshot.items() if key != "events_by_ins_code"}, ensure_ascii=False),
        flush=True,
    )

    results = []
    total = len(market)
    started = time.perf_counter()
    stock_scan_started = time.perf_counter()
    print(f"Fetching daily histories with {SCAN_WORKERS} bounded workers...", flush=True)

    # Use a truly serial path when SCAN_WORKERS=1. A one-thread executor
    # still overlaps the worker with main-thread DataFrame pruning/GC; the
    # full-market diagnostic exposed a native pandas crash in that overlap.
    # Retain validated indicator frames until composite ranking selects the
    # actual report/chart candidates, then release them after report creation.
    if SCAN_WORKERS <= 1:
        completed = 0
        for index, (_, row) in enumerate(market.iterrows(), start=1):
            try:
                result = analyze_symbol(
                    row.copy(), benchmark_histories,
                    corporate_action_index.get(str(row.get("ins_code", "")).strip(), {}),
                )
            except Exception as exc:
                print(
                    f"SYMBOL_SCAN_ERROR: index={index} | {type(exc).__name__}: {exc} | "
                    f"memory={json.dumps(_memory_snapshot_mb(), ensure_ascii=False)}",
                    flush=True,
                )
                result = {
                    "symbol": str(row.get("symbol", f"serial-{index}")),
                    "ins_code": str(row.get("ins_code", "")),
                    "score": None, "rating": "error", "date": None, "close": None,
                    "points": None, "available_points": None, "reasons": [],
                    "error": f"{type(exc).__name__}: {exc}",
                }
            results.append(result)
            completed += 1
            if completed % 25 == 0 or completed == total:
                collected_objects = gc.collect()
                elapsed = time.perf_counter() - started
                rate = completed / elapsed if elapsed > 0 else 0
                remaining = (total - completed) / rate if rate > 0 else 0
                print(
                    f"Progress: {completed}/{total} | elapsed={elapsed:.0f}s | ETA={remaining:.0f}s | "
                    f"gc_collected={collected_objects} | memory={json.dumps(_memory_snapshot_mb(), ensure_ascii=False)}",
                    flush=True,
                )
                _write_scan_progress(
                    "stock_history_scan", completed=completed, total=total, pending=total-completed,
                    elapsed_seconds=round(elapsed, 1), eta_seconds=round(remaining, 1),
                )
                _write_stock_checkpoint(results, universe_counts)
    else:
        # Parallel mode remains bounded and is opt-in only after single-thread
        # stability has been demonstrated on the full market.
        with ThreadPoolExecutor(max_workers=SCAN_WORKERS) as executor:
            futures = {
                executor.submit(
                    analyze_symbol, row.copy(), benchmark_histories,
                    corporate_action_index.get(str(row.get("ins_code", "")).strip(), {}),
                ): index
                for index, (_, row) in enumerate(market.iterrows(), start=1)
            }
            pending = set(futures)
            completed = 0
            while pending:
                done, pending = wait(pending, timeout=30, return_when=FIRST_COMPLETED)
                if not done:
                    elapsed = time.perf_counter() - started
                    _write_scan_progress(
                        "stock_history_scan_waiting",
                        completed=completed, total=total, pending=len(pending),
                        elapsed_seconds=round(elapsed, 1),
                        pending_instrument_indices=sorted(futures[item] for item in pending)[:20],
                    )
                    continue
                for future in done:
                    try:
                        results.append(future.result())
                    except Exception as exc:
                        print(
                            f"SYMBOL_WORKER_ERROR: index={futures[future]} | "
                            f"{type(exc).__name__}: {exc} | "
                            f"memory={json.dumps(_memory_snapshot_mb(), ensure_ascii=False)}",
                            flush=True,
                        )
                        results.append({
                            "symbol": f"worker-{futures[future]}",
                            "ins_code": "", "score": None, "rating": "error",
                            "date": None, "close": None, "points": None,
                            "available_points": None, "reasons": [],
                            "error": f"{type(exc).__name__}: {exc}",
                        })
                    completed += 1
                elapsed = time.perf_counter() - started
                rate = completed / elapsed if elapsed > 0 else 0
                remaining = (total - completed) / rate if rate > 0 else 0
                _write_scan_progress(
                    "stock_history_scan", completed=completed, total=total, pending=len(pending),
                    elapsed_seconds=round(elapsed, 1), eta_seconds=round(remaining, 1),
                )
                if completed % 25 < len(done) or completed == total:
                    _write_stock_checkpoint(results, universe_counts)

    market_quote_index = {
        str(row.get("ins_code", "")).strip(): row.to_dict()
        for _, row in market.iterrows()
    }
    for item in results:
        item["corporate_action_feed_status"] = corporate_action_snapshot.get("status", "unavailable")
        attach_live_market_quote(
            item,
            market_quote_index.get(str(item.get("ins_code", "")).strip()),
            marketwatch_snapshot_at_utc,
        )
        item["corporate_action_feed_source_counts"] = corporate_action_snapshot.get("source_counts", {})

    print(f"STOCK HISTORY SCAN COMPLETE: {len(results)} symbols in {time.perf_counter() - stock_scan_started:.1f}s", flush=True)

    # One bulk investor-type snapshot is shared across the whole market scan.
    # Missing/partial fields are reported as unavailable; they are never coerced to zero.
    try:
        client_type_frame = get_client_type_all()
        client_type_index = index_client_type_rows(client_type_frame.to_dict("records"))
        for item in results:
            item["money_flow"] = summarize_client_type(client_type_index.get(str(item.get("ins_code", "")).strip()))
        investor_flow_status = {"status": "available", "records": len(client_type_index)}
    except Exception as exc:
        investor_flow_status = {"status": "unavailable", "error": f"{type(exc).__name__}: {exc}"}
        for item in results:
            item["money_flow"] = {"status": "unavailable", "reason": "Bulk client-type feed unavailable."}
    print("INVESTOR FLOW SNAPSHOT:", json.dumps(investor_flow_status, ensure_ascii=False), flush=True)

    # Audit only the initial top technical shortlist; all other stocks remain
    # outside the final ranking until their trade-volume integrity is checked.
    initial_frame = pd.DataFrame(results)
    initial_scored = initial_frame[initial_frame["score"].notna()].sort_values(
        ["score", "available_points"], ascending=[False, False]
    )
    shortlist_indices = initial_scored.head(30).index.tolist()
    # Reconcile raw TSETMC trades for an expanded technical shortlist before
    # composite scoring and final candidate selection. Unknown/canceled rows
    # remain visible; only exact deduplicated, explicitly valid volume can pass.
    print(f"TRADE_DETAIL_AUDIT_START: {len(shortlist_indices)} shortlist instruments", flush=True)
    for audit_position, index in enumerate(shortlist_indices, start=1):
        results[index] = validate_trade_volume(results[index])
        print(
            f"TRADE_DETAIL_AUDIT_PROGRESS: {audit_position}/{len(shortlist_indices)} "
            f"{results[index].get('symbol')} status={results[index].get('volume_audit_status')} "
            f"canceled_rows={(results[index].get('volume_audit') or {}).get('canceled_rows')}",
            flush=True,
        )
    print("TRADE_DETAIL_AUDIT_COMPLETE", flush=True)
    # Codal is an optional enrichment source, never a dependency of the core scan.
    # Default OFF prevents network timeouts/rate limits from delaying market reports.
    codal_enabled = os.getenv("SCANNER_ENABLE_CODAL", "false").strip().lower() in {"1", "true", "yes", "on"}
    if codal_enabled:
        codal_ingestion = enrich_shortlist_with_codal(results, limit=10)
    else:
        codal_ingestion = {
            "status": "skipped_by_default",
            "checked_symbols": 0,
            "fundamental_score_applied": False,
            "note": "Codal enrichment is optional; set SCANNER_ENABLE_CODAL=true to run it. Core market scan does not wait for Codal.",
        }
    print("CODAL DISCLOSURE DISCOVERY:", json.dumps(codal_ingestion, ensure_ascii=False), flush=True)
    _write_scan_progress("stock_analysis_complete", symbols=len(results))
    breadth_snapshot = market_breadth(market)
    breadth_snapshot["market_regime"] = classify_market_regime(breadth_snapshot, benchmark_status)
    chart_history_cache = {
        str(item.get("ins_code", "")).strip(): item.get("_indicators")
        for item in results
        if str(item.get("ins_code", "")).strip()
        and isinstance(item.get("_indicators"), pd.DataFrame)
        and not item.get("_indicators").empty
    }
    for item in results:
        advanced = item.get("advanced_analysis")
        if isinstance(advanced, dict):
            advanced["market_breadth"] = breadth_snapshot
        item.update(calculate_composite_score(item))
        item.pop("_indicators", None)

    frame = pd.DataFrame(results)
    if frame.empty:
        print("No symbols could be analyzed.")
        return

    scored = frame[
        frame["score"].notna()
        & frame["volume_audit_status"].isin(["verified", "unverified", "unavailable", "deferred_by_project_scope"])
    ].sort_values(["score", "available_points"], ascending=[False, False])
    display = scored.head(TOP_N)

    print("\nTOP TECHNICAL CANDIDATES")
    if display.empty:
        print("No symbols had sufficient validated data for scoring.")
    else:
        columns = [
            "symbol", "date", "close", "score", "rating",
            "points", "available_points",
        ]
        print(display[columns].to_string(index=False))
        print("\nTRADE PLAN, SIGNAL QUALITY AND RISK/REWARD")
        for _, item in display.iterrows():
            plan = item.get("trade_plan")
            quality = item.get("signal_quality_score")
            composite = item.get("composite_score")
            coverage = item.get("composite_coverage_pct")
            print(
                f"\n{item['symbol']} | technical={item.get('score')} | "
                f"signal_quality={quality} ({item.get('signal_quality_label', 'unavailable')}) | "
                f"composite={composite} | coverage={coverage}%"
            )
            live_quote = item.get("live_quote") if isinstance(item.get("live_quote"), dict) else {}
            print(
                f"  LIVE: last={live_quote.get('last_trade_price')} | "
                f"official_close={live_quote.get('official_closing_price')} | "
                f"quote_status={live_quote.get('status')} | "
                f"execution={item.get('live_execution_status')} | "
                f"snapshot={live_quote.get('snapshot_received_at_utc')}"
            )
            if isinstance(plan, dict):
                print(
                    f"  Daily technical reference close={plan.get('entry_reference')} | "
                    f"S20={plan.get('support_20')} | R20={plan.get('resistance_20')} | "
                    f"ATR14={plan.get('atr_14')}"
                )
                print(
                    f"  Reference risk: stop={plan.get('stop_loss_reference')} | "
                    f"T1={plan.get('target_1_2R')} (R/R={plan.get('legacy_reward_risk_target_1')}) | "
                    f"T2={plan.get('target_2_3R')} (R/R={plan.get('legacy_reward_risk_target_2')}) | "
                    f"T3={plan.get('target_3_4R')} (R/R={plan.get('reward_risk_target_3')}) | "
                    "exit split=40/30/30"
                )
                if plan.get("pullback_entry_status") == "available":
                    print(
                        f"  PULLBACK: entry={plan.get('pullback_entry_low')}–{plan.get('pullback_entry_high')} | "
                        f"stop={plan.get('pullback_stop_loss')} | "
                        f"T1={plan.get('pullback_target_1_zone_low')}–{plan.get('pullback_target_1_zone_high')} "
                        f"(R/R={plan.get('pullback_reward_risk_target_1')}) | "
                        f"T2={plan.get('pullback_target_2_zone_low')}–{plan.get('pullback_target_2_zone_high')} "
                        f"(R/R={plan.get('pullback_reward_risk_target_2')})"
                    )
                else:
                    print(f"  PULLBACK: unavailable ({plan.get('pullback_entry_status')})")
                print(
                    f"  BREAKOUT: status={plan.get('breakout_status')} | "
                    f"trigger={plan.get('breakout_trigger')} | "
                    f"retest={plan.get('breakout_retest_zone_low')}–{plan.get('breakout_retest_zone_high')} | "
                    f"stop={plan.get('breakout_stop_loss')} | "
                    f"T1={plan.get('breakout_target_1_zone_low')}–{plan.get('breakout_target_1_zone_high')} "
                    f"(R/R={plan.get('breakout_reward_risk_target_1')}) | "
                    f"T2={plan.get('breakout_target_2_zone_low')}–{plan.get('breakout_target_2_zone_high')} "
                    f"(R/R={plan.get('breakout_reward_risk_target_2')})"
                )
            print(f"  Reasons: {'، '.join(item['reasons'])}")

    report = _write_reports(frame, scored, universe_counts=universe_counts, market_context={"breadth": breadth_snapshot, "market_regime": breadth_snapshot.get("market_regime"), "benchmarks": benchmark_status, "investor_flow": investor_flow_status})
    report["summary"]["codal_ingestion"] = codal_ingestion
    report["summary"]["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    (REPORT_DIR / "scan_summary.json").write_text(json.dumps(report["summary"], ensure_ascii=False, indent=2), encoding="utf-8")
    candidate_lists = build_candidate_lists(scored, REPORT_DIR)
    report["summary"]["candidate_lists"] = candidate_lists

    # Render charts for the union of the top-20 list and the independent
    # ready-for-entry-review list (which can include names outside top 20).
    stock_chart_candidates = []
    seen_stock_codes = set()
    for list_name in ("top_20_stocks", "ready_for_entry_review_10"):
        for candidate in candidate_lists.get("lists", {}).get(list_name, []):
            code = str(candidate.get("ins_code", "")).strip()
            if code and code not in seen_stock_codes:
                seen_stock_codes.add(code)
                stock_chart_candidates.append(candidate)
    print(f"STOCK_CHARTS_START: {len(stock_chart_candidates)} candidates", flush=True)

    def _load_missing_stock_chart_history(ins_code: str):
        raw_history = get_daily_history(ins_code, pause=0, preserve_invalid=True)
        valid_history, _ = prepare_valid_history(raw_history)
        if len(valid_history) < MIN_HISTORY:
            return None
        return calculate_indicators(valid_history)

    stock_chart_history_recovery = recover_missing_chart_histories(
        stock_chart_candidates, chart_history_cache, _load_missing_stock_chart_history,
        max_attempts=30,
    )
    report["summary"]["stock_chart_history_recovery"] = stock_chart_history_recovery
    print("STOCK_CHART_HISTORY_RECOVERY:", json.dumps(stock_chart_history_recovery, ensure_ascii=False), flush=True)
    stock_chart_report = generate_chart_pack(
        stock_chart_candidates, chart_history_cache,
        REPORT_DIR / "charts" / "stocks", "stock",
        progress_callback=lambda kind, done, total, symbol: _write_scan_progress(
            f"{kind}_chart_generation", completed=done, total=total, last_symbol=symbol
        ),
    )
    report["summary"]["stock_chart_report"] = stock_chart_report
    print("STOCK CHART PACK:", json.dumps({
        "requested": len(stock_chart_candidates),
        "generated": stock_chart_report["charts_generated"],
        "validated": stock_chart_report.get("charts_validated", 0),
        "failed": stock_chart_report["charts_failed"],
        "manifest": stock_chart_report["manifest_json"],
    }, ensure_ascii=False), flush=True)

    # Release temporary refetches that are not part of the investor top-20 cache.
    investor_codes = set(scored.head(TOP_N)["ins_code"].astype(str).str.strip())
    for recovered_code in stock_chart_history_recovery.get("recovered_codes", []):
        if recovered_code not in investor_codes:
            chart_history_cache.pop(recovered_code, None)

    # Investor-ready deliverables use the exact scored top-20 universe, which can
    # differ from the filtered candidate-list union above. Recover any missing
    # histories for these exact symbols before building the investor dashboards.
    investor_chart_candidates = scored.head(TOP_N).to_dict("records")
    investor_chart_history_recovery = recover_missing_chart_histories(
        investor_chart_candidates, chart_history_cache,
        _load_missing_stock_chart_history, max_attempts=TOP_N,
    )
    report["summary"]["investor_chart_history_recovery"] = investor_chart_history_recovery
    print("INVESTOR_CHART_HISTORY_RECOVERY:", json.dumps(
        investor_chart_history_recovery, ensure_ascii=False
    ), flush=True)

    # Investor-ready deliverables: one narrative per top-20 symbol, transparent
    # horizon scorecards (1w through 20y), and a clean OHLC dashboard per symbol.
    investor_pack = generate_investor_pack(scored, chart_history_cache, REPORT_DIR)
    report["summary"]["investor_pack"] = investor_pack
    print("INVESTOR PRESENTATION PACK:", json.dumps(investor_pack, ensure_ascii=False), flush=True)
    # Repeat the complete per-symbol rationale in the Actions log after the ranking
    # table so users can understand every selection without opening the ZIP artifact.
    narrative_path = REPORT_DIR / "investor_stock_paragraphs.md"
    if narrative_path.exists():
        print("\\nDETAILED TECHNICAL RATIONALE — AFTER TOP CANDIDATES TABLE", flush=True)
        print(narrative_path.read_text(encoding="utf-8"), flush=True)
    else:
        print("DETAILED TECHNICAL RATIONALE UNAVAILABLE: investor narrative file was not generated.", flush=True)

    (REPORT_DIR / "scan_summary.json").write_text(json.dumps(report["summary"], ensure_ascii=False, indent=2), encoding="utf-8")
    print("CANDIDATE LISTS:", json.dumps(candidate_lists["counts"], ensure_ascii=False), flush=True)
    summary = report["summary"]
    print("\nSCAN SUMMARY")
    print("Market instruments:", summary["market_instruments"])
    print("Scored symbols:", summary["scored_symbols"])
    print("Strong:", summary["strong_symbols"])
    print("Watch:", summary["watch_symbols"])
    print("Insufficient history:", summary["insufficient_history"])
    print("Errors:", summary["errors"])
    print("CSV report:", report["csv"])
    print("JSON report:", report["json"])
    print("\nSeparate universes: stocks=yVal 300 | rights=yVal 301 | facility rights=yVal 302 | fund units=yVal 303.")
    fund_scan_started = time.perf_counter()
    _write_scan_progress("fund_scan_start", funds=len(funds))
    print("Scanning only verified target funds from Fund/GetFunds; unclassified yVal=303 records are not treated as fund IDs.", flush=True)
    fund_frame = scan_fund_universe(funds)
    fund_report = _write_fund_reports(fund_frame)
    fund_summary = fund_report["summary"]
    fund_summary["fund_universe_audit"] = fund_universe_filter
    fund_summary["fund_universe_source"] = "TSETMC Fund/GetFunds types 6 (stock) and 5 (commodity)"
    (REPORT_DIR / "fund_summary.json").write_text(
        json.dumps(fund_summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    funds.to_csv(REPORT_DIR / "fund_universe.csv", index=False, encoding="utf-8-sig")
    (REPORT_DIR / "fund_universe_audit.json").write_text(
        json.dumps(fund_universe_filter, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Fund charts use the same price-channel/scenario engine but remain in
    # a separate output directory and are never mixed with stock rankings.
    fund_chart_candidates = fund_summary.get("candidates", [])
    fund_chart_history_cache = {}
    for candidate in fund_chart_candidates:
        code = str(candidate.get("ins_code", "")).strip()
        if not code:
            continue
        try:
            print(f"FUND_CHART_HISTORY_START: {candidate.get('symbol', code)}", flush=True)
            raw_fund_history = get_daily_history(code, pause=0, preserve_invalid=True)
            valid_fund_history, _ = prepare_valid_history(raw_fund_history)
            if len(valid_fund_history) >= 60:
                fund_chart_history_cache[code] = calculate_indicators(valid_fund_history)
        except Exception as exc:
            print(f"FUND CHART HISTORY ERROR {candidate.get('symbol', code)}: {type(exc).__name__}: {exc}", flush=True)
        finally:
            print(f"FUND_CHART_HISTORY_END: {candidate.get('symbol', code)}", flush=True)
    fund_chart_report = generate_chart_pack(
        fund_chart_candidates, fund_chart_history_cache,
        REPORT_DIR / "charts" / "funds", "fund",
        progress_callback=lambda kind, done, total, symbol: _write_scan_progress(
            f"{kind}_chart_generation", completed=done, total=total, last_symbol=symbol
        ),
    )
    fund_summary["chart_report"] = fund_chart_report
    (REPORT_DIR / "fund_summary.json").write_text(
        json.dumps(fund_summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("FUND CHART PACK:", json.dumps({
        "requested": len(fund_chart_candidates),
        "generated": fund_chart_report["charts_generated"],
        "failed": fund_chart_report["charts_failed"],
        "manifest": fund_chart_report["manifest_json"],
    }, ensure_ascii=False), flush=True)
    print("\nFUND SCAN SUMMARY")
    print("Fund units scanned:", fund_summary["fund_units_scanned"])
    print("Funds scored:", fund_summary["funds_scored"])
    print("Strong funds:", fund_summary["strong_funds"])
    print("Watch funds:", fund_summary["watch_funds"])
    print("Fund CSV report:", fund_report["csv"])
    print("Fund JSON report:", fund_report["json"])
    print("FUND HISTORY SCAN COMPLETE: " + str(len(fund_frame)) + " funds in " + f"{time.perf_counter() - fund_scan_started:.1f}s", flush=True)
    _write_scan_progress("completed", elapsed_seconds=round(time.perf_counter() - run_started, 1))
    print("TOTAL SCAN ELAPSED SECONDS:", round(time.perf_counter() - run_started, 1), flush=True)
    print("This release scores common stocks (yVal=300) and verified target funds (TSETMC Fund API types 6/5) separately; rights (yVal=301) scoring remains next.")
    print("This ranking is a technical screen, not a buy order or guarantee.")


if __name__ == "__main__":
    # If a provider call or analysis stage stalls, periodically emit every
    # Python thread's stack to the Actions log so the exact blocking location
    # can be diagnosed instead of seeing only a long-running step.
    faulthandler.dump_traceback_later(300, repeat=True)
    try:
        main()
    finally:
        faulthandler.cancel_dump_traceback_later()
