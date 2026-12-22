"""Multi-symbol Tehran market technical screener.

Scores use validated daily history. Trade levels are mechanical chart references,
not personalized advice or automatic orders.
"""
from __future__ import annotations

import gc
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from data.market_data import get_market_watch, get_daily_history, get_index_history, get_trade_history, get_current_trade_history, get_client_type_all, get_corporate_action_events, get_instrument_info, get_closing_price_info
from data.universe_coverage import build_marketwatch_universe_coverage
from data.benchmark import BENCHMARK_INSTRUMENTS
from data.market3_metadata import enrich_market3_metadata
from data.trade_data import audit_trade_history, audit_trade_sessions
from data.data_quality import check_history, prepare_history
from data.indicators import calculate_indicators
from data.advanced_analysis import multi_timeframe_trend, volume_profile, risk_diagnostics, market_breadth, relative_strength, classify_market_regime
from data.flow_analysis import index_client_type_rows, summarize_client_type
from data.price_patterns import analyze_price_patterns
from data.price_action import analyze_price_action
from data.fibonacci import analyze_fibonacci
from data.divergence import analyze_divergences
from data.signal_quality import analyze_signal_quality
from data.scoring import add_volume_average, score_latest_signal
from data.fund_scoring import score_fund_history
from data.fund_universe import build_target_fund_universe
from data.trade_horizon_ranking import build_trade_horizon_rankings
from data.volume_audit_selection import select_volume_audit_indices
from data.market_classification import classify_market3_instruments
from data.codal_data import enrich_shortlist_with_codal
from data.candidate_lists import build_candidate_lists
from data.composite_scoring import calculate_composite_score
from data.historical_analysis import apply_inferred_price_adjustments, analyze_history_horizons
from data.chart_reports import generate_chart_pack
from data.investor_presentation import generate_investor_pack
from data.investor_pdf import generate_investor_pdf
from data.trade_decision import apply_trade_decisions


MIN_HISTORY = 60
SCAN_WORKERS = 1  # Serial symbol/fund processing after native segmentation fault under concurrency.
TOP_N = 20
# The backtest gets a wider research universe than the investor-facing top-20
# report, while keeping the Actions runtime bounded.
# Backtest a wider technical shortlist by default to reduce (not eliminate)
# selection bias while staying within the bounded Actions runtime.
BACKTEST_STOCK_TOP_N = max(TOP_N, min(150, int(os.getenv("SCANNER_BACKTEST_STOCK_TOP_N", "150"))))
BACKTEST_FUND_TOP_N = max(TOP_N, min(100, int(os.getenv("SCANNER_BACKTEST_FUND_TOP_N", "25"))))
# Audit up to 100 highest-ranked technical candidates so the post-audit
# composite shortlist is less likely to contain unaudited names. The cap keeps
# per-instrument TSETMC calls bounded; override with SCANNER_VOLUME_AUDIT_TOP_N.
VOLUME_AUDIT_TOP_N = max(TOP_N, min(100, int(os.getenv("SCANNER_VOLUME_AUDIT_TOP_N", "100"))))
HORIZON_VOLUME_AUDIT_TOP_N = max(0, min(25, int(os.getenv("SCANNER_HORIZON_VOLUME_AUDIT_TOP_N", "25"))))
VOLUME_AUDIT_MAX_TOTAL = VOLUME_AUDIT_TOP_N + 2 * HORIZON_VOLUME_AUDIT_TOP_N
# Bound the historical sample to keep the live scan within its runtime budget.
# The latest-session audit still covers the full configured top-100 shortlist.
# Historical trade-status reconciliation covers the entire investor-facing
# top-20 shortlist by default, not only its first half.
HISTORICAL_VOLUME_AUDIT_TOP_N = max(
    1, min(20, int(os.getenv("SCANNER_HISTORICAL_VOLUME_AUDIT_TOP_N", "20")))
)
HISTORICAL_VOLUME_AUDIT_SESSIONS = max(
    0, min(3, int(os.getenv("SCANNER_HISTORICAL_VOLUME_AUDIT_SESSIONS", "2")))
)
COMMON_STOCK_YVAL = 300
RIGHTS_YVAL = 301
FACILITY_RIGHT_YVAL = 302
FUND_UNIT_YVAL = 303
REPORT_DIR = Path("reports")



def validate_live_quote_snapshot(
    item: dict,
    instrument_info: dict,
    info: dict,
    current_session_date: int | str | None = None,
) -> dict:
    """Validate quote identity, session date and provider price bounds.

    A quote dated on the current Tehran session may legitimately be newer than
    the latest completed daily-history bar. It is accepted only with a valid
    intraday timestamp and provider-bounded prices; prior-session quotes still
    require an exact daily-history date and close match.
    """
    requested_code = str(item.get("ins_code", "")).strip()
    returned_code = str(
        (instrument_info or {}).get("insCode")
        or (instrument_info or {}).get("ins_code")
        or ""
    ).strip()
    result = {
        "live_quote_status": "unavailable",
        "live_last": None,
        "live_close": None,
        "live_quote_date": None,
        "live_quote_time": None,
        "live_quote_session_mode": None,
        "live_market_state": None,
        "live_quote_source": "GetClosingPriceInfo",
        "live_quote_error": None,
    }
    if not requested_code.isdigit() or returned_code != requested_code:
        result["live_quote_status"] = "identity_unverified"
        result["live_quote_error"] = (
            f"Instrument identity mismatch: requested={requested_code or 'missing'} "
            f"returned={returned_code or 'missing'}"
        )
        return result

    info = info if isinstance(info, dict) else {}
    last_value = pd.to_numeric(pd.Series([info.get("pDrCotVal")]), errors="coerce").iloc[0]
    close_value = pd.to_numeric(pd.Series([info.get("pClosing")]), errors="coerce").iloc[0]
    quote_date = pd.to_numeric(pd.Series([info.get("dEven")]), errors="coerce").iloc[0]
    expected_date = pd.to_numeric(pd.Series([item.get("date")]), errors="coerce").iloc[0]
    state = info.get("instrumentState") if isinstance(info.get("instrumentState"), dict) else {}

    if pd.isna(quote_date) or quote_date <= 0:
        result["live_quote_error"] = "Quote date is missing or invalid"
        return result

    if current_session_date is None:
        try:
            current_session_date = datetime.now(ZoneInfo("Asia/Tehran")).strftime("%Y%m%d")
        except Exception:
            current_session_date = datetime.now().strftime("%Y%m%d")
    current_date_value = pd.to_numeric(
        pd.Series([current_session_date]), errors="coerce"
    ).iloc[0]

    if pd.notna(expected_date) and expected_date > 0 and int(quote_date) == int(expected_date):
        session_mode = "daily_history_session"
    elif (
        pd.notna(current_date_value)
        and int(quote_date) == int(current_date_value)
        and (pd.isna(expected_date) or expected_date <= 0 or int(quote_date) > int(expected_date))
    ):
        session_mode = "current_session_intraday"
    else:
        result.update({
            "live_quote_status": "stale_or_date_mismatch",
            "live_quote_date": int(quote_date),
            "live_quote_error": (
                f"Quote date mismatch: quote={int(quote_date)} "
                f"daily_history={int(expected_date) if pd.notna(expected_date) else 'missing'} "
                f"current_tehran_session={int(current_date_value) if pd.notna(current_date_value) else 'unknown'}"
            ),
        })
        return result
    result["live_quote_session_mode"] = session_mode

    if session_mode == "current_session_intraday":
        quote_time = pd.to_numeric(
            pd.Series([info.get("hEven")]), errors="coerce"
        ).iloc[0]
        if pd.isna(quote_time) or quote_time <= 0:
            result.update({
                "live_quote_status": "incomplete",
                "live_quote_date": int(quote_date),
                "live_quote_error": "Current-session quote has no valid intraday time.",
            })
            return result

    price_min = pd.to_numeric(pd.Series([info.get("priceMin")]), errors="coerce").iloc[0]
    price_max = pd.to_numeric(pd.Series([info.get("priceMax")]), errors="coerce").iloc[0]
    if pd.notna(price_min) and price_min > 0 and pd.notna(price_max) and price_max >= price_min:
        for label, value in (("Last trade", last_value), ("Closing price", close_value)):
            if pd.notna(value) and value > 0 and not price_min <= value <= price_max:
                result["live_quote_error"] = f"{label} is outside provider daily price limits"
                return result

    if pd.isna(last_value) or last_value <= 0 or pd.isna(close_value) or close_value <= 0:
        result["live_quote_status"] = "incomplete"
        result["live_quote_date"] = int(quote_date)
        result["live_quote_error"] = "Last trade or closing price is missing/non-positive."
        return result

    expected_close = pd.to_numeric(pd.Series([item.get("close")]), errors="coerce").iloc[0]
    if (
        session_mode == "daily_history_session"
        and pd.notna(expected_close) and expected_close > 0
        and float(close_value) != float(expected_close)
    ):
        result.update({
            "live_quote_status": "close_mismatch",
            "live_quote_date": int(quote_date),
            "live_quote_error": f"Per-instrument close {float(close_value)} does not match daily-history close {float(expected_close)}",
        })
        return result

    result.update({
        "live_quote_status": "valid",
        "live_last": float(last_value),
        "live_close": float(close_value),
        "live_quote_date": int(quote_date),
        "live_quote_time": info.get("hEven"),
        "live_quote_session_mode": session_mode,
        "live_market_state": state.get("cEtavalTitle"),
    })
    return result



def select_final_live_quote_indices(results: list[dict], limit: int = TOP_N) -> list[int]:
    """Select quote requests from the fail-closed technical research ranking."""
    frame = pd.DataFrame(results)
    if frame.empty or "score" not in frame or "volume_audit_status" not in frame:
        return []
    frame = frame[
        frame["score"].notna()
        & frame["volume_audit_status"].isin([
            "verified", "unverified", "unavailable",
            "not_audited_volume_rule_excluded",
        ])
    ].copy()
    if frame.empty:
        return []
    for column in ("score", "composite_coverage_pct", "available_points", "median_turnover_20d"):
        if column not in frame.columns:
            frame[column] = np.nan
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    # Composite and technical scores are not validated predictors yet. Keep a
    # transparent technical-score display order while entry approval is gated.
    frame["_ranking_score"] = frame["score"]
    return frame.sort_values(
        ["_ranking_score", "composite_coverage_pct", "available_points", "median_turnover_20d"],
        ascending=[False, False, False, False], kind="stable",
    ).head(max(0, int(limit))).index.tolist()


def split_tal_instruments(instruments: pd.DataFrame):
    """Split regular shares, user-confirmed TAL, and special trading variants."""
    return classify_market3_instruments(instruments)


def count_instrument_universes(instruments: pd.DataFrame) -> dict:
    """Count regular shares and special suffix variants without double-counting."""
    yval = pd.to_numeric(instruments["yVal"], errors="coerce")
    common = instruments.loc[yval == COMMON_STOCK_YVAL].copy()
    regular, tal, special, audit = classify_market3_instruments(common)
    return {
        "common_stocks": int(len(common)),
        "regular_common_stocks": int(len(regular)),
        "tal_market_instruments": int(len(tal)),
        "special_market_variants": int(len(special)),
        "odd_lot_variants": int(audit.get("odd_lot_variant_count", 0)),
        "compensation_market_variants": int(audit.get("compensation_market_variant_count", 0)),
        "block_trade_variants": int(audit.get("block_trade_variant_count", 0)),
        "unresolved_special_market_variants": int(audit.get("unresolved_special_variant_count", 0)),
        "unresolved_suffix3_common_stocks": int(audit.get("unresolved_suffix3_count", 0)),
        "rights": int((yval == RIGHTS_YVAL).sum()),
        "facility_rights": int((yval == FACILITY_RIGHT_YVAL).sum()),
        "fund_units": int((yval == FUND_UNIT_YVAL).sum()),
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

    # Technical history is built from the official close/high/low/volume.
    # A missing pDrCotVal (last-trade quote) is audited separately and must
    # not roll the whole instrument back to an older session.
    required_ohlcv = ["close", "high", "low", "volume"]
    valid = (
        history["date"].notna()
        & (history["date"] > 0)
        & history[required_ohlcv].notna().all(axis=1)
        & (history[required_ohlcv] > 0).all(axis=1)
        & (history["high"] >= history["low"])
    )
    # If a last-trade quote exists, it must be within the session range.
    # A missing/zero quote is allowed because close/high/low/volume remain usable.
    last_missing = history["last"].isna() | (history["last"] <= 0)
    last_in_range = history["last"].between(history["low"], history["high"], inclusive="both")
    valid &= last_missing | last_in_range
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

    The default 20-session plan is the short-term reference; a 120-session
    plan supplies a separate medium-term reference. Neither is an order.
    """
    try:
        lookback_sessions = int(lookback_sessions)
    except (TypeError, ValueError):
        return None
    if lookback_sessions < 10 or indicators is None or len(indicators) < lookback_sessions + 1:
        return None
    latest = indicators.iloc[-1]
    prior = indicators.iloc[-lookback_sessions-1:-1]
    close_series = pd.to_numeric(indicators["close"], errors="coerce")
    close = pd.to_numeric(pd.Series([latest.get("close")]), errors="coerce").iloc[0]
    atr_period = 60 if lookback_sessions >= 60 else 14
    if atr_period == 14:
        atr = pd.to_numeric(pd.Series([latest.get("ATR_14")]), errors="coerce").iloc[0]
    else:
        # Medium-term plans use a 60-session average true range, not the
        # short-term ATR14. Require full data coverage; never silently fall back.
        highs_all = pd.to_numeric(indicators["high"], errors="coerce")
        lows_all = pd.to_numeric(indicators["low"], errors="coerce")
        previous_close = close_series.shift(1)
        true_range = pd.concat([
            highs_all - lows_all,
            (highs_all - previous_close).abs(),
            (lows_all - previous_close).abs(),
        ], axis=1).max(axis=1)
        atr_series = true_range.rolling(atr_period, min_periods=atr_period).mean()
        atr = pd.to_numeric(pd.Series([atr_series.iloc[-1]]), errors="coerce").iloc[0]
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

    pullback_stop = min(support - 0.5 * float(atr), pullback_low - 0.6 * float(atr)) if pullback_available else None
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
        "atr_14": round(float(atr), 4) if atr_period == 14 else None,
        "atr_period": atr_period,
        "atr_value": round(float(atr), 4),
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
        # Risk-multiple projections are scenarios, not chart-derived price targets.
        # Keep the prior-window resistance visible so consumers can flag targets
        # that require a confirmed breakout rather than presenting them as nearby
        # structural resistance.
        "target_interpretation": "risk_multiple_scenarios_not_structural_levels",
        "legacy_targets_actionable": False,
        "structural_resistance_reference": round(resistance, 4),
        "pullback_target_1_structural_status": (
            "within_prior_resistance" if pullback_available and p_t1 <= resistance
            else "beyond_prior_resistance_requires_breakout_confirmation" if pullback_available
            else "unavailable"
        ),
        "pullback_target_2_structural_status": (
            "within_prior_resistance" if pullback_available and p_t2 <= resistance
            else "beyond_prior_resistance_requires_breakout_confirmation" if pullback_available
            else "unavailable"
        ),
        "breakout_targets_require_confirmation": True,
        "method": f"prior_{lookback_sessions}_session_support_resistance_atr{atr_period}_zones_v3",
        "disclaimer": "Conditional chart references; confirm regular trades, cancellation audit, liquidity and market regime.",
    }


def extract_horizon_history_cache(results: list[dict]) -> dict:
    """Retain compact 120-session OHLCV history for every scanned symbol.

    Indicator frames remain capped to TOP_N for memory-safe chart rendering;
    horizon ranking needs a compact price/volume window for the whole universe.
    """
    cache = {}
    for item in results:
        code = str(item.get("ins_code", "")).strip()
        history = item.pop("_horizon_history", None)
        if (
            code and isinstance(history, pd.DataFrame) and not history.empty
            and {"date", "close", "volume"}.issubset(history.columns)
        ):
            chart_columns = [column for column in ("date", "close", "high", "low", "volume") if column in history.columns]
            cache[code] = history[chart_columns].tail(120).copy()
    return cache


def _symbol_stage(symbol: str, stage: str) -> None:
    """Emit a flushed breadcrumb so a native crash can be tied to one symbol and stage."""
    print(f"SYMBOL_STAGE: {symbol} | {stage} | {datetime.now(timezone.utc).isoformat()}", flush=True)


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
        "volume_audit_status": "not_checked",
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
        "trade_plan": None,
        "trade_plan_by_horizon": {},
    }
    try:
        _symbol_stage(symbol, "history_fetch_start")
        raw = get_daily_history(ins_code, pause=0, preserve_invalid=True)
        _symbol_stage(symbol, "history_prepare_start")
        history, audit = prepare_valid_history(raw)
        symbol_events = corporate_action_events if isinstance(corporate_action_events, dict) else {}
        history, adjustment_audit = apply_inferred_price_adjustments(history, symbol_events)
        result["_horizon_history"] = history[[column for column in ("date", "close", "high", "low", "volume") if column in history.columns]].tail(120).copy()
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
            # Experimental diagnostics are report-only until walk-forward
            # evidence supports any effect on ranking or trade eligibility.
            "signal_quality_experimental": analyze_signal_quality(
                history, benchmark_histories
            ),
        }
        _symbol_stage(symbol, "scoring_start")
        signal = score_latest_signal(indicators)
        result["_score_without_volume"] = score_latest_signal(
            indicators, excluded_rules={"volume_expansion"}
        )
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
            "score_coverage_pct": signal["score_coverage_pct"],
            "minimum_score_coverage_pct": signal["minimum_score_coverage_pct"],
            "core_family_coverage_threshold": signal["core_family_coverage_threshold"],
            "core_family_coverage_passed": signal["core_family_coverage_passed"],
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
        return result



def apply_unverified_volume_policy(results: list[dict], audited_indices: list[int]) -> None:
    """Keep the full-market ranking while excluding unverified volume evidence.

    Only the initial top-N shortlist receives raw trade-detail reconciliation.
    Other scored symbols retain their technical signal with the volume-expansion
    rule removed, and are explicitly marked as not audited rather than dropped.
    """
    audited = set(audited_indices)
    for index, item in enumerate(results):
        fallback = item.pop("_score_without_volume", None)
        if index in audited:
            continue
        if isinstance(fallback, dict):
            for key in (
                "score", "rating", "points", "available_points", "reasons",
                "unavailable", "signal_quality_score", "signal_quality_label",
                "signal_quality_calibration", "breakout_status",
            ):
                if key in fallback:
                    item[key] = fallback[key]
        item["volume_audit_status"] = "not_audited_volume_rule_excluded"
        item["volume_rule_included"] = False
        item["volume_audit"] = {
            "status": "not_audited",
            "volume_expansion_rule": "excluded_from_score",
            "reason": "Raw trade-detail reconciliation is limited to the initial top-N shortlist.",
        }


def get_latest_trade_rows(ins_code: str, date: int | str, current_session_date: int | str | None = None):
    """Fetch current-session trades from GetTrade; use dated history otherwise.

    GetTrade is the current/last-session endpoint. Its rows are accepted only
    when every row carries the exact requested dEven. Empty, stale, or
    date-unverifiable responses fall back to the explicit-date history endpoint.
    """
    date_text = str(date).strip()
    if not date_text.isdigit():
        raise ValueError("date must contain only digits (YYYYMMDD)")
    if current_session_date is None:
        current_session_date = datetime.now(ZoneInfo("Asia/Tehran")).strftime("%Y%m%d")
    current_date_text = str(current_session_date).strip()
    current_error = None

    if date_text == current_date_text:
        try:
            current_rows = get_current_trade_history(ins_code)
            if current_rows:
                row_dates = []
                missing_dates = 0
                for row in current_rows:
                    value = row.get("dEven")
                    if value is None or not str(value).strip().isdigit():
                        missing_dates += 1
                    else:
                        row_dates.append(str(value).strip())
                if not missing_dates and set(row_dates) == {date_text}:
                    return current_rows, "current_trade", None
                if missing_dates:
                    current_error = "current_trade_rows_missing_session_date"
                else:
                    current_error = (
                        "current_trade_session_date_mismatch:"
                        + ",".join(sorted(set(row_dates)))
                    )
            else:
                current_error = "current_trade_endpoint_empty"
        except Exception as exc:
            current_error = f"{type(exc).__name__}: {exc}"

    rows = get_trade_history(ins_code, date_text, mode="false")
    return rows, "trade_history", current_error


def validate_trade_volume(result: dict, historical_session_count: int = 0) -> dict:
    """Verify latest volume and optionally sample recent prior trade sessions.

    Only explicitly valid, non-duplicate rows are counted. Canceled and
    unknown-status rows remain separately visible. Block instruments are
    never inferred or merged into regular-symbol volume.
    """
    indicators = result.get("_indicators")
    if indicators is None or indicators.empty:
        result["volume_audit_status"] = "unavailable"
        result["volume_rule_included"] = False
        result["historical_volume_audit_status"] = "unavailable"
        result["historical_volume_audit"] = {"status": "unavailable", "reason": "history_missing"}
        return result

    latest = indicators.iloc[-1]
    date = int(latest["date"])
    daily_volume = float(latest["volume"])
    try:
        rows, latest_trade_source, current_trade_endpoint_error = get_latest_trade_rows(
            result["ins_code"], date
        )
        _, audit = audit_trade_history(rows, daily_volume=daily_volume)
        valid_volume = float(audit["valid_volume_after_dedup_and_cancellation"])
        volume_matches_daily = (
            abs(valid_volume - daily_volume) <= max(1.0, abs(daily_volume) * 1e-6)
        )
        # A latest-session aggregate that exactly reconciles to the official
        # daily volume can resolve nTran collisions for the volume check. The
        # collision remains explicitly reported for row-level/manual review.
        row_statuses_complete = (
            audit["unknown_status_rows"] == 0
            and audit["invalid_volume_rows"] == 0
        )
        latest_trusted = bool(row_statuses_complete and volume_matches_daily)

        historical_inputs = []
        if historical_session_count > 0:
            history_dates = pd.to_numeric(indicators["date"], errors="coerce")
            history_volumes = pd.to_numeric(indicators["volume"], errors="coerce")
            previous = indicators.loc[
                history_dates.lt(date) & history_dates.gt(0) & history_volumes.gt(0)
            ].tail(historical_session_count)
            for _, session in previous.iterrows():
                session_date = int(session["date"])
                session_volume = float(session["volume"])
                try:
                    session_rows = get_trade_history(
                        result["ins_code"], session_date, mode="false",
                        timeout=(4, 10), retries=1,
                    )
                    historical_inputs.append({
                        "date": session_date,
                        "daily_volume": session_volume,
                        "rows": session_rows,
                    })
                except Exception as session_exc:
                    historical_inputs.append({
                        "date": session_date,
                        "daily_volume": session_volume,
                        "error": f"{type(session_exc).__name__}: {session_exc}",
                    })
                time.sleep(0.10)
            historical_audit = audit_trade_sessions(historical_inputs)
            if len(historical_inputs) < historical_session_count:
                historical_audit["status"] = "partial"
                historical_audit["reason"] = "insufficient_prior_sessions_for_requested_sample"
        else:
            historical_audit = audit_trade_sessions([])

        historical_status = historical_audit.get("status", "unavailable")
        historical_trusted = historical_status in {"verified", "not_requested"}
        trusted = bool(latest_trusted and historical_trusted)

        result["historical_volume_audit"] = historical_audit
        result["historical_volume_audit_status"] = historical_status
        result["volume_audit"] = {
            "date": date,
            "source": latest_trade_source,
            "current_trade_endpoint_error": current_trade_endpoint_error,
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
            "volume_complete": bool(row_statuses_complete),
            "valid_volume_matches_daily": bool(volume_matches_daily),
            "ntran_collisions_resolved_by_daily_volume": bool(
                audit["ntran_collision_groups"] > 0 and volume_matches_daily and row_statuses_complete
            ),
            "historical_session_audit": historical_audit,
            "trusted": trusted,
        }
        result["volume_audit_status"] = "verified" if trusted else "unverified"
        if not latest_trusted:
            result["volume_audit"]["volume_gate_reason"] = "latest_session_not_reconciled"
        elif not historical_trusted:
            result["volume_audit"]["volume_gate_reason"] = "recent_historical_sessions_not_reconciled"
    except Exception as exc:
        trusted = False
        result["volume_audit_status"] = "unavailable"
        result["historical_volume_audit_status"] = "unavailable"
        result["historical_volume_audit"] = {
            "status": "unavailable",
            "error": f"{type(exc).__name__}: {exc}",
        }
        result["volume_audit"] = {
            "date": date,
            "error": f"{type(exc).__name__}: {exc}",
        }

    result["volume_rule_included"] = bool(trusted)
    if not trusted:
        signal = score_latest_signal(indicators, excluded_rules={"volume_expansion"})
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
            "score_coverage_pct": signal["score_coverage_pct"],
            "minimum_score_coverage_pct": signal["minimum_score_coverage_pct"],
            "core_family_coverage_threshold": signal["core_family_coverage_threshold"],
            "core_family_coverage_passed": signal["core_family_coverage_passed"],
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
    backtest_display = scored.head(BACKTEST_FUND_TOP_N).copy()
    backtest_columns = [
        column for column in (
            "symbol", "ins_code", "industry_code", "score", "rating", "date",
            "close", "median_turnover_20d", "history_quality_status",
        ) if column in backtest_display.columns
    ]
    backtest_csv_path = REPORT_DIR / "fund_backtest_candidates.csv"
    if "ins_code" in backtest_display.columns:
        backtest_output = backtest_display[backtest_columns].drop_duplicates("ins_code")
    else:
        backtest_output = pd.DataFrame(columns=["symbol", "ins_code"])
    backtest_output.to_csv(backtest_csv_path, index=False, encoding="utf-8-sig")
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
        "backtest_universe_candidates": int(len(backtest_display)),
        "backtest_candidates_csv": str(backtest_csv_path),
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
        for key in ("symbol", "ins_code", "score", "rating", "date", "close",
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


def _normalize_fund_text(value) -> str:
    text = str(value or "").strip().replace("ي", "ی").replace("ك", "ک")
    return " ".join(text.split())


def filter_target_funds(funds: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Keep only equity, leveraged, and saffron commodity funds.

    Classification is deliberately conservative and uses TSETMC symbol/name
    metadata. Unknown fund types are excluded rather than silently ranked.
    """
    if funds is None or funds.empty:
        return (funds.copy() if isinstance(funds, pd.DataFrame) else pd.DataFrame()), {
            "input_count": 0, "included_count": 0, "excluded_count": 0,
            "included_by_type": {"equity": 0, "leveraged": 0, "saffron": 0},
        }
    included, types = [], {"equity": 0, "leveraged": 0, "saffron": 0}
    for index, row in funds.iterrows():
        symbol = _normalize_fund_text(row.get("symbol", ""))
        name = _normalize_fund_text(row.get("name", ""))
        label = f"{symbol} {name}"
        if "زعفران" in label:
            kind = "saffron"
        elif "اهرم" in label:
            kind = "leveraged"
        elif any(term in label for term in ("سهامی", "سهامى", "در سهام", "اوراق بهادار سهام")):
            kind = "equity"
        else:
            continue
        included.append(index)
        types[kind] += 1
    selected = funds.loc[included].copy().reset_index(drop=True)
    audit = {
        "input_count": int(len(funds)),
        "included_count": int(len(selected)),
        "excluded_count": int(len(funds) - len(selected)),
        "included_by_type": types,
        "classification_method": "conservative_symbol_name_keyword_match",
        "excluded_policy": "unknown_or_non_equity_fund_types_excluded",
    }
    return selected, audit


def scan_fund_universe(funds: pd.DataFrame) -> pd.DataFrame:
    """Scan yVal=303 investment units independently with bounded parallel requests."""
    if funds.empty:
        return pd.DataFrame(columns=["symbol", "ins_code", "ready", "score", "rating", "error"])
    results = []
    total = len(funds)
    print(f"Fetching fund histories with {SCAN_WORKERS} workers...", flush=True)
    if SCAN_WORKERS <= 1:
        completed = 0
        for _, row in funds.iterrows():
            symbol = str(row.get("symbol", ""))
            try:
                results.append(analyze_fund_symbol(row.copy()))
            except Exception as exc:
                results.append({
                    "symbol": symbol or "unknown", "ins_code": "",
                    "ready": False, "score": None, "rating": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                })
            completed += 1
            if completed % 5 == 0 or completed == total:
                partial_funds = pd.DataFrame(results)
                _write_fund_reports(partial_funds)
                _write_scan_progress(
                    "fund_history_scan", completed=completed, total=total,
                    pending=total-completed,
                    scored=int(partial_funds["score"].notna().sum()),
                )
                print(f"Fund progress: {completed}/{total}; pending={total-completed}; partial reports saved", flush=True)
    else:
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
                        "fund_history_scan", completed=completed, total=total,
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
        # Research-only display sort; composite score failed chronological
        # holdout validation and must not control the live candidate order.
        summary_display["_ranking_score"] = summary_display["score"]
        sort_columns = ["_ranking_score", "composite_coverage_pct", "available_points", "median_turnover_20d"]
        summary_display = summary_display.sort_values(
            sort_columns, ascending=[False] * len(sort_columns), kind="stable"
        ).copy()
        backtest_display = summary_display.head(BACKTEST_STOCK_TOP_N).copy()
        backtest_columns = [
            column for column in (
                "symbol", "ins_code", "industry_code", "score", "composite_score",
                "composite_coverage_pct", "rating", "date", "close",
                "volume_audit_status", "history_quality_status",
                "historical_volume_audit_status", "corporate_actions_status",
            ) if column in backtest_display.columns
        ]
        backtest_csv_path = REPORT_DIR / "backtest_candidates.csv"
        backtest_display[backtest_columns].drop_duplicates("ins_code").to_csv(
            backtest_csv_path, index=False, encoding="utf-8-sig"
        )
        summary_display = summary_display.head(TOP_N).copy()
        summary_display.insert(0, "rank", range(1, len(summary_display) + 1))
    else:
        backtest_display = summary_display.copy()
        backtest_csv_path = REPORT_DIR / "backtest_candidates.csv"
        pd.DataFrame(columns=["symbol", "ins_code", "industry_code"]).to_csv(
            backtest_csv_path, index=False, encoding="utf-8-sig"
        )
    display = summary_display.drop(columns=["_horizon_history", "_score_without_volume"], errors="ignore").copy()

    if not display.empty:
        display["reasons"] = display["reasons"].apply(
            lambda values: " | ".join(values) if isinstance(values, list) else ""
        )
        display["trade_plan"] = display["trade_plan"].apply(
            lambda value: json.dumps(value, ensure_ascii=False)
            if isinstance(value, dict) else ""
        )
        for pattern_column in ("price_patterns", "price_action", "fibonacci", "divergences", "advanced_analysis", "fundamental_analysis", "money_flow", "codal", "history_horizons", "adjustment_audit", "audit", "trade_plan_by_horizon"):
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
        "backtest_universe_candidates": int(len(backtest_display)),
        "backtest_candidates_csv": str(backtest_csv_path),
        "multi_horizon_diagnostics_csv": str(horizon_csv_path),
        "candidates": [],
        "market_context": market_context or {"status": "not_available"},
        "notes": [
            "Scores are based on validated daily closing history.",
            "Entry, support, resistance, stop and targets are mechanical references, not orders.",
            "The volume-expansion rule is retained only for shortlisted symbols whose raw trade rows fully reconcile; for all other symbols it is excluded from scoring.",
            "Canceled and unknown-status trades are disclosed separately; block instruments are never merged into regular-symbol volume.",
            "Elliott/classical patterns and price-action structures are heuristic evidence only and do not alter the base score pending walk-forward validation.",
            "Fundamental scoring is withheld until comparable Codal statement periods, units, currency and consolidation basis are verified.",
            "Market breadth is calculated on common stocks only; funds, rights and derivatives are excluded from that breadth snapshot.",
            "Codal lookup is limited to the top technical shortlist and may be unavailable due to Codal rate limits or network restrictions.",
            "Technical ranking currently runs only on yVal=300 common stocks.",
            "The separate backtest_candidates.csv expands the research shortlist beyond the investor-facing top 20; it remains a current-snapshot shortlist, not a point-in-time full-market universe.",
            "Fund units (yVal=303) and rights (yVal=301) are retained as separate universes for dedicated scoring; they are not discarded.",
        ],
    }
    def _json_optional(value, default=None):
        """Convert pandas missing scalars to JSON null (or a safe default)."""
        if value is None:
            return default
        try:
            if pd.isna(value):
                return default
        except (TypeError, ValueError):
            pass
        if hasattr(value, "item"):
            try:
                return value.item()
            except (TypeError, ValueError):
                pass
        return value

    for _, row in summary_display.iterrows():
        item = {
            "symbol": str(row["symbol"]),
            "date": int(row["date"]),
            "close": float(row["close"]),
            "live_quote_status": _json_optional(row.get("live_quote_status"), "not_requested"),
            "live_last": _json_optional(row.get("live_last")),
            "live_close": _json_optional(row.get("live_close")),
            "live_quote_date": _json_optional(row.get("live_quote_date")),
            "live_quote_time": _json_optional(row.get("live_quote_time")),
            "live_quote_session_mode": _json_optional(row.get("live_quote_session_mode")),
            "live_market_state": _json_optional(row.get("live_market_state")),
            "live_quote_source": _json_optional(row.get("live_quote_source")),
            "live_quote_error": _json_optional(row.get("live_quote_error")),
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
            "historical_volume_audit_status": row.get("historical_volume_audit_status", "not_requested"),
            "historical_volume_audit": row.get("historical_volume_audit"),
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



def scan_rights_universe(rights: pd.DataFrame, benchmark_histories: dict | None = None,
                         corporate_action_events: dict | None = None) -> pd.DataFrame:
    """Score yVal=301 rights separately; never treat them as ordinary shares."""
    columns = ["symbol", "ins_code", "date", "close", "score", "technical_rating",
               "signal_quality_score", "signal_quality_label", "trade_plan",
               "execution_eligibility", "volume_audit_status", "error"]
    if rights.empty:
        frame = pd.DataFrame(columns=columns)
        _write_rights_reports(frame)
        return frame

    results = []
    total = len(rights)
    print(f"RIGHTS_SCAN_START: {total} yVal=301 instruments; diagnostic-only scoring", flush=True)
    for index, (_, row) in enumerate(rights.iterrows(), start=1):
        ins_code = str(row.get("ins_code", "")).strip()
        symbol_events = (
            corporate_action_events.get(ins_code, {})
            if isinstance(corporate_action_events, dict) else {}
        )
        item = analyze_symbol(row.copy(), benchmark_histories, symbol_events)
        # Rights do not inherit common-stock volume-expansion evidence. No
        # rights-specific turnover/liquidity certification exists yet.
        apply_unverified_volume_policy([item], [])
        item["technical_rating"] = item.get("rating")
        item["rating"] = "rights_diagnostic_only" if item.get("score") is not None else item.get("rating")
        item["instrument_type"] = "rights"
        item["execution_eligibility"] = "blocked_pending_rights_liquidity_and_trade_audit"
        item["volume_audit_status"] = "not_audited_rights_specific"
        item["volume_rule_included"] = False
        item["block_trade_status"] = "not_assessed"
        item["corporate_actions_status"] = "not_exchange_verified"
        results.append(item)
        if index % 10 == 0 or index == total:
            partial = pd.DataFrame(results)
            _write_rights_reports(partial)
            _write_scan_progress("rights_history_scan", completed=index, total=total,
                                 scored=int(partial["score"].notna().sum()))
            print(f"RIGHTS_PROGRESS: {index}/{total}; scored={int(partial['score'].notna().sum())}", flush=True)



    frame = pd.DataFrame(results)
    _write_rights_reports(frame)
    return frame


def _write_rights_reports(frame: pd.DataFrame) -> dict:
    """Write isolated rights diagnostics; outputs never enter stock rankings."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    all_path = REPORT_DIR / "rights_all_scores.csv"
    candidate_path = REPORT_DIR / "rights_candidates.csv"
    summary_path = REPORT_DIR / "rights_summary.json"
    clean = frame.drop(columns=["_indicators", "_horizon_history", "_score_without_volume"], errors="ignore").copy()
    for column in clean.columns:
        if not clean.empty and clean[column].map(lambda value: isinstance(value, (dict, list))).any():
            clean[column] = clean[column].apply(
                lambda value: json.dumps(value, ensure_ascii=False, default=str)
                if isinstance(value, (dict, list)) else value
            )
    if "score" in clean.columns:
        clean = clean.sort_values("score", ascending=False, na_position="last")
    clean.to_csv(all_path, index=False, encoding="utf-8-sig")
    scored = clean[clean["score"].notna()] if "score" in clean.columns else clean.iloc[0:0]
    scored.head(TOP_N).to_csv(candidate_path, index=False, encoding="utf-8-sig")
    raw = frame.copy()
    scored_raw = raw[raw["score"].notna()] if "score" in raw.columns else raw.iloc[0:0]
    summary = {
        "instrument_type": "rights",
        "yVal": RIGHTS_YVAL,
        "universe_count": int(len(frame)),
        "scored_count": int(len(scored_raw)),
        "insufficient_history_count": int((frame.get("rating", pd.Series(dtype=str)) == "insufficient_history").sum()),
        "error_count": int((frame.get("rating", pd.Series(dtype=str)) == "error").sum()),
        "diagnostic_only": True,
        "execution_eligibility": "blocked_pending_rights_liquidity_and_trade_audit",
        "volume_policy": "volume_expansion_excluded_from_score; no rights-specific trade-detail reconciliation",
        "corporate_action_policy": "not_exchange_verified",
        "outputs": {"all_scores_csv": str(all_path), "candidates_csv": str(candidate_path)},
        "notes": [
            "Rights (yVal=301) are scored and ranked independently from common stocks and fund units.",
            "Technical score, signal quality and trade-plan levels are diagnostics, not buy/sell signals.",
            "No entry is eligible until rights-specific liquidity, valid-trade volume and price-limit checks are implemented.",
            "Rights are never merged into yVal=300 common-stock rankings or investor packs.",
        ],
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary

def main():
    run_started = time.perf_counter()
    print("TEHRAN STOCK MARKET — TECHNICAL SCREENER", flush=True)
    print("PERFORMANCE: multi-horizon diagnostics use one-pass calculations; no repeated full indicator scoring per lookback.", flush=True)
    print("Signals use validated daily closes; trade levels are reference estimates.", flush=True)
    _write_scan_progress("market_watch_start")
    all_instruments = get_market_watch(instrument_types=None)
    coverage_audit = build_marketwatch_universe_coverage(all_instruments)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / "marketwatch_universe_coverage.json").write_text(
        json.dumps(coverage_audit, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    pd.DataFrame(coverage_audit["flow_yval_cross_tab"]).to_csv(
        REPORT_DIR / "marketwatch_flow_yval_counts.csv",
        index=False,
        encoding="utf-8-sig",
    )
    print(
        "MARKETWATCH_UNIVERSE_COVERAGE:",
        json.dumps({
            "total_rows": coverage_audit["total_rows"],
            "unique_ins_codes": coverage_audit["unique_ins_codes"],
            "duplicate_ins_code_rows": coverage_audit["duplicate_ins_code_rows"],
            "missing_flow_rows": coverage_audit["missing_flow_rows"],
            "yval_300_by_flow": coverage_audit["yval_300_by_flow"],
            "flow_yval_cross_tab": coverage_audit["flow_yval_cross_tab"],
        }, ensure_ascii=False),
        flush=True,
    )
    _write_scan_progress("market_watch_complete", instruments=len(all_instruments))
    if "yVal" not in all_instruments.columns:
        raise ValueError("Instrument type metadata yVal is required to split market universes.")
    # Resolve blank market-title metadata through the exact-code instrument-info
    # endpoint. Broad flow codes are not sufficient to classify suffix-3 rows.
    common_stock_universe = all_instruments[
        pd.to_numeric(all_instruments["yVal"], errors="coerce") == COMMON_STOCK_YVAL
    ].copy().reset_index(drop=True)
    common_stock_universe, market3_metadata_audit = enrich_market3_metadata(
        common_stock_universe,
        get_instrument_info,
        cache_path=REPORT_DIR / "market3_metadata_cache.json",
        cache_ttl_days=14,
    )
    for metadata_column in ("cgrValCotTitle", "cgrValCot", "flowTitle", "flow"):
        metadata_by_code = common_stock_universe.set_index("ins_code")[metadata_column].to_dict()
        all_instruments[metadata_column] = all_instruments["ins_code"].map(metadata_by_code).combine_first(
            all_instruments.get(metadata_column, pd.Series(index=all_instruments.index, dtype=object))
        )
    universe_counts = count_instrument_universes(all_instruments)
    # Separate TAL, odd-lot, compensation-market and block-market variants
    # before daily-history scoring. Keep them in dedicated audit files; never
    # merge their prices or volumes into the underlying regular-market ticker.
    common_stock_universe = all_instruments[
        all_instruments["yVal"] == COMMON_STOCK_YVAL
    ].copy().reset_index(drop=True)
    market, tal_market, special_market_variants, market3_audit = split_tal_instruments(common_stock_universe)
    market3_audit["metadata_enrichment"] = market3_metadata_audit
    market = market.reset_index(drop=True)
    tal_market = tal_market.reset_index(drop=True)
    special_market_variants = special_market_variants.reset_index(drop=True)
    unresolved_market3 = special_market_variants[
        special_market_variants.get(
            "special_market_classification", pd.Series(index=special_market_variants.index, dtype=str)
        ).isin(["suffix3_variant_subtype_unverified", "unresolved_special_variant"])
    ].copy()
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    market.to_csv(REPORT_DIR / "regular_common_stocks.csv", index=False, encoding="utf-8-sig")
    tal_market.to_csv(REPORT_DIR / "confirmed_tal_instruments.csv", index=False, encoding="utf-8-sig")
    special_market_variants.to_csv(REPORT_DIR / "special_market_variants.csv", index=False, encoding="utf-8-sig")
    special_market_variants[special_market_variants["special_market_classification"] == "odd_lot_variant"].to_csv(
        REPORT_DIR / "odd_lot_variants.csv", index=False, encoding="utf-8-sig"
    )
    special_market_variants[special_market_variants["special_market_classification"] == "compensation_market_variant"].to_csv(
        REPORT_DIR / "compensation_market_variants.csv", index=False, encoding="utf-8-sig"
    )
    special_market_variants[special_market_variants["special_market_classification"] == "block_trade_variant"].to_csv(
        REPORT_DIR / "block_trade_variants.csv", index=False, encoding="utf-8-sig"
    )
    unresolved_market3.to_csv(REPORT_DIR / "unresolved_special_market_variants.csv", index=False, encoding="utf-8-sig")
    unresolved_market3[unresolved_market3.get(
        "symbol", pd.Series(index=unresolved_market3.index, dtype=str)
    ).astype(str).str.endswith("3")].to_csv(
        REPORT_DIR / "unclassified_suffix3_instruments.csv", index=False, encoding="utf-8-sig"
    )
    (REPORT_DIR / "market3_classification_audit.json").write_text(
        json.dumps(market3_audit, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (REPORT_DIR / "market3_metadata_enrichment_audit.json").write_text(
        json.dumps(market3_metadata_audit, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    all_funds = all_instruments[all_instruments["yVal"] == FUND_UNIT_YVAL].copy().reset_index(drop=True)
    funds, fund_universe_filter = build_target_fund_universe(all_instruments)
    print(f"All typed market-watch instruments received: {len(all_instruments)}")
    print("Instrument universes:", json.dumps(universe_counts, ensure_ascii=False), flush=True)
    print(f"Regular common stocks queued for technical scoring: {len(market)}")
    print(f"Confirmed TAL instruments isolated from regular scoring: {len(tal_market)}")
    print(
        "SPECIAL_MARKET_VARIANTS:",
        json.dumps(market3_audit, ensure_ascii=False),
        flush=True,
    )
    print(f"Special trading variants kept separate from regular scoring: {len(special_market_variants)}")
    print(f"Unresolved special variants withheld from scoring: {len(unresolved_market3)}")
    print("MARKET3_CLASSIFICATION_AUDIT:", json.dumps(market3_audit, ensure_ascii=False), flush=True)
    print("FIXED_FUND_UNIVERSE_STATUS:", json.dumps(fund_universe_filter, ensure_ascii=False), flush=True)
    print(f"Target funds queued (equity/leveraged/saffron): {len(funds)} of {len(all_funds)}")

    # Fetch benchmark histories once per run, not once per stock. Index volume may
    # be zero, so relative-strength validation intentionally uses date and close only.
    benchmark_histories = {}
    benchmark_status = {}
    for benchmark_name, benchmark_code in BENCHMARK_INSTRUMENTS.items():
        print(f"BENCHMARK_START: {benchmark_name}", flush=True)
        try:
            benchmark_raw = get_index_history(benchmark_code)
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

    # A one-thread executor still overlaps worker analysis with main-thread
    # DataFrame pruning and garbage collection. Use a truly serial path when
    # SCAN_WORKERS=1 to avoid native pandas crashes in that overlap.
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
                    f"SYMBOL_SCAN_ERROR: index={index} | {type(exc).__name__}: {exc}",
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
                retained_frames, pruned_frames = _prune_indicator_cache(
                    results, keep=VOLUME_AUDIT_TOP_N
                )
                collected_objects = gc.collect()
                elapsed = time.perf_counter() - started
                rate = completed / elapsed if elapsed > 0 else 0
                remaining = (total - completed) / rate if rate > 0 else 0
                print(
                    f"INDICATOR_CACHE: retained={retained_frames} pruned={pruned_frames} "
                    f"limit={VOLUME_AUDIT_TOP_N} gc_collected={collected_objects}",
                    flush=True,
                )
                print(
                    f"Progress: {completed}/{total} | elapsed={elapsed:.0f}s | ETA={remaining:.0f}s",
                    flush=True,
                )
                _write_scan_progress(
                    "stock_history_scan", completed=completed, total=total,
                    pending=total-completed, elapsed_seconds=round(elapsed, 1),
                    eta_seconds=round(remaining, 1),
                )
                _write_stock_checkpoint(results, universe_counts)
    else:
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
                        results.append({
                            "symbol": f"worker-{futures[future]}", "ins_code": "",
                            "score": None, "rating": "error", "date": None,
                            "close": None, "points": None, "available_points": None,
                            "reasons": [], "error": f"{type(exc).__name__}: {exc}",
                        })
                    completed += 1
                retained_frames, pruned_frames = _prune_indicator_cache(
                    results, keep=VOLUME_AUDIT_TOP_N
                )
                elapsed = time.perf_counter() - started
                rate = completed / elapsed if elapsed > 0 else 0
                remaining = (total - completed) / rate if rate > 0 else 0
                _write_scan_progress(
                    "stock_history_scan", completed=completed, total=total,
                    pending=len(pending), elapsed_seconds=round(elapsed, 1),
                    eta_seconds=round(remaining, 1),
                )
                if completed % 25 < len(done) or completed == total:
                    _write_stock_checkpoint(results, universe_counts)

    for item in results:
        item["corporate_action_feed_status"] = corporate_action_snapshot.get("status", "unavailable")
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

    # Audit a bounded union of technical and horizon leaders. Un-audited symbols
    # remain visible in diagnostic rankings but cannot pass the volume evidence gate.
    audit_selection = select_volume_audit_indices(
        results,
        technical_limit=VOLUME_AUDIT_TOP_N,
        horizon_limit=HORIZON_VOLUME_AUDIT_TOP_N,
        max_total=VOLUME_AUDIT_MAX_TOTAL,
    )
    shortlist_indices = audit_selection["indices"]
    historical_audit_indices = set(
        audit_selection["technical_indices"][:HISTORICAL_VOLUME_AUDIT_TOP_N]
    )

    print(
        f"Trade-detail volume audit: {len(audit_selection['technical_indices'])} technical + "
        f"{audit_selection['horizon_added']} additional horizon-ranked candidates "
        f"({len(shortlist_indices)} total; cap={VOLUME_AUDIT_MAX_TOTAL}) using one bounded worker...",
        flush=True,
    )
    if HISTORICAL_VOLUME_AUDIT_SESSIONS and historical_audit_indices:
        print(
            f"HISTORICAL_VOLUME_AUDIT: sampling {HISTORICAL_VOLUME_AUDIT_SESSIONS} prior sessions "
            f"for {len(historical_audit_indices)} highest-ranked initial candidates "
            f"(bounded request timeout 4s connect / 10s read, one retry)",
            flush=True,
        )
    if shortlist_indices:
        with ThreadPoolExecutor(max_workers=1) as audit_executor:
            audit_futures = {
                audit_executor.submit(
                    validate_trade_volume,
                    results[index],
                    HISTORICAL_VOLUME_AUDIT_SESSIONS if index in historical_audit_indices else 0,
                ): index
                for index in shortlist_indices
            }
            audited = 0
            for future in as_completed(audit_futures):
                index = audit_futures[future]
                try:
                    results[index] = future.result()
                except Exception as exc:
                    results[index]["volume_audit_status"] = "unavailable"
                    results[index]["volume_rule_included"] = False
                    results[index]["volume_audit"] = {"error": f"{type(exc).__name__}: {exc}"}
                audited += 1
                print(
                    f"VOLUME_AUDIT_PROGRESS: {audited}/{len(shortlist_indices)} "
                    f"| symbol={results[index].get('symbol')} "
                    f"| status={results[index].get('volume_audit_status')}",
                    flush=True,
                )
                _write_scan_progress(
                    "trade_volume_audit",
                    completed=audited, total=len(shortlist_indices),
                    last_symbol=results[index].get("symbol"),
                    last_status=results[index].get("volume_audit_status"),
                )
    apply_unverified_volume_policy(results, shortlist_indices)
    apply_trade_decisions(results)
    print(
        "VOLUME_POLICY: raw trade-detail audit for bounded technical + horizon shortlist; "
        "volume-expansion evidence excluded from all non-audited symbols",
        flush=True,
    )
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
    horizon_history_cache = extract_horizon_history_cache(results)
    print(
        f"HORIZON_HISTORY_CACHE: {len(horizon_history_cache)} symbols with compact 120-session history",
        flush=True,
    )
    for item in results:
        advanced = item.get("advanced_analysis")
        if isinstance(advanced, dict):
            advanced["market_breadth"] = breadth_snapshot
        item.update(calculate_composite_score(item))
        item.pop("_indicators", None)

    # Live quote validation is intentionally performed AFTER volume-policy
    # adjustments and composite scoring. The final top-20 ranking can differ
    # from the initial technical shortlist, so quoting earlier leaves gaps.
    live_quote_indices = select_final_live_quote_indices(results, limit=TOP_N)

    def fetch_live_quote(index):
        item = results[index]
        quote = {
            "symbol": item.get("symbol"),
            "ins_code": str(item.get("ins_code", "")).strip(),
            "live_quote_status": "unavailable",
            "live_last": None,
            "live_close": None,
            "live_quote_date": None,
            "live_quote_time": None,
            "live_quote_session_mode": None,
            "live_market_state": None,
            "live_quote_source": "GetClosingPriceInfo",
            "live_quote_error": None,
        }
        try:
            if not quote["ins_code"].isdigit():
                raise ValueError("Instrument code is missing or invalid")
            instrument_info = get_instrument_info(quote["ins_code"])
            info = get_closing_price_info(quote["ins_code"])
            quote.update(validate_live_quote_snapshot(item, instrument_info, info))
        except Exception as exc:
            quote["live_quote_error"] = f"{type(exc).__name__}: {exc}"
        return index, quote

    live_quote_rows = []
    with ThreadPoolExecutor(max_workers=4) as quote_executor:
        quote_futures = [
            quote_executor.submit(fetch_live_quote, index)
            for index in live_quote_indices
        ]
        for future in as_completed(quote_futures):
            index, quote = future.result()
            results[index].update({
                key: value for key, value in quote.items()
                if key not in {"symbol", "ins_code"}
            })
            live_quote_rows.append(quote)

    live_quote_order = {
        str(results[index].get("ins_code", "")).strip(): rank
        for rank, index in enumerate(live_quote_indices)
    }
    live_quote_rows.sort(
        key=lambda row: live_quote_order.get(row["ins_code"], len(live_quote_order))
    )
    live_quote_frame = pd.DataFrame(live_quote_rows)
    live_quote_frame.to_csv(
        REPORT_DIR / "live_quote_shortlist.csv", index=False, encoding="utf-8-sig"
    )
    quote_status_counts = (
        live_quote_frame["live_quote_status"].fillna("unavailable").value_counts().to_dict()
        if not live_quote_frame.empty else {}
    )
    live_quote_summary = {
        "source": "TSETMC ClosingPrice/GetClosingPriceInfo/{insCode}",
        "requested": len(live_quote_rows),
        "valid": int(quote_status_counts.get("valid", 0)),
        "current_session_intraday": int(
            live_quote_frame.get("live_quote_session_mode", pd.Series(dtype=str))
            .eq("current_session_intraday").sum()
        ),
        "daily_history_session": int(
            live_quote_frame.get("live_quote_session_mode", pd.Series(dtype=str))
            .eq("daily_history_session").sum()
        ),
        "incomplete": int(quote_status_counts.get("incomplete", 0)),
        "identity_unverified": int(quote_status_counts.get("identity_unverified", 0)),
        "stale_or_date_mismatch": int(quote_status_counts.get("stale_or_date_mismatch", 0)),
        "close_mismatch": int(quote_status_counts.get("close_mismatch", 0)),
        "unavailable": int(quote_status_counts.get("unavailable", 0)),
        "other_statuses": {
            str(status): int(count) for status, count in quote_status_counts.items()
            if status not in {
                "valid", "incomplete", "identity_unverified",
                "stale_or_date_mismatch", "close_mismatch", "unavailable",
            }
        },
        "non_valid": int(len(live_quote_rows) - quote_status_counts.get("valid", 0)),
        "scope": "final technical-score research-ranked top 20 after volume-policy adjustments",
        "ranking": "technical_score, composite_coverage_pct, available_points, median_turnover_20d; research-only, not an approved entry signal",
    }
    (REPORT_DIR / "live_quote_summary.json").write_text(
        json.dumps(live_quote_summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("LIVE_QUOTE_FINAL_TOP20:", json.dumps(live_quote_summary, ensure_ascii=False), flush=True)
    # Re-evaluate the entry gates now that final-ranked symbols have live quotes.
    apply_trade_decisions(results)

    frame = pd.DataFrame(results)
    if frame.empty:
        print("No symbols could be analyzed.")
        return

    scored = frame[
        frame["score"].notna()
        & frame["volume_audit_status"].isin([
            "verified", "unverified", "unavailable",
            "not_audited_volume_rule_excluded",
        ])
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
            if isinstance(plan, dict):
                # Shared close-reference levels are audit diagnostics only.
                # They are not actionable scenarios and must not be presented
                # as the entry/stop/target plan for either horizon.
                print(
                    f"  LEGACY REFERENCE ONLY (NOT AN ENTRY PLAN): close={plan.get('entry_reference')} | "
                    f"S20={plan.get('support_20')} | R20={plan.get('resistance_20')} | "
                    f"legacy_stop={plan.get('stop_loss_reference')} | "
                    f"legacy_targets={plan.get('target_1_2R')}/{plan.get('target_2_3R')}/{plan.get('target_3_4R')}"
                )
                if plan.get("pullback_entry_status") == "available":
                    print(
                        f"  LEGACY 20-SESSION PULLBACK REFERENCE: entry={plan.get('pullback_entry_low')}–{plan.get('pullback_entry_high')} | "
                        f"stop={plan.get('pullback_stop_loss')} | "
                        f"targets={plan.get('pullback_target_1')}/{plan.get('pullback_target_2')}/{plan.get('pullback_target_3')}"
                    )
                else:
                    print(f"  LEGACY 20-SESSION PULLBACK: unavailable ({plan.get('pullback_entry_status')})")
            print(f"  Reasons: {'، '.join(item['reasons'])}")

    report = _write_reports(frame, scored, universe_counts=universe_counts, market_context={"breadth": breadth_snapshot, "market_regime": breadth_snapshot.get("market_regime"), "benchmarks": benchmark_status, "investor_flow": investor_flow_status})
    report["summary"]["codal_ingestion"] = codal_ingestion
    report["summary"]["fund_universe_filter"] = fund_universe_filter
    report["summary"]["market3_classification"] = {
        key: value for key, value in market3_audit.items()
        if key not in {"confirmed_tal_symbols", "special_market_variant_symbols", "unresolved_suffix3_symbols"}
    }
    report["summary"]["marketwatch_source"] = (
        str(all_instruments["marketwatch_source"].dropna().iloc[0])
        if "marketwatch_source" in all_instruments and all_instruments["marketwatch_source"].notna().any()
        else "unknown"
    )
    report["summary"]["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    (REPORT_DIR / "scan_summary.json").write_text(json.dumps(report["summary"], ensure_ascii=False, indent=2), encoding="utf-8")
    candidate_lists = build_candidate_lists(scored, REPORT_DIR)
    report["summary"]["candidate_lists"] = candidate_lists

    # Independent rankings and support/resistance-based trade plans for
    # the requested 1-2 week and 3-6 month horizons.
    trade_horizon_report = build_trade_horizon_rankings(scored, horizon_history_cache, REPORT_DIR)
    report["summary"]["trade_horizon_rankings"] = {
        "summary_json": trade_horizon_report["summary_json"],
        "rankings": {
            key: {
                "label": value["label"],
                "eligible_symbols": value["eligible_symbols"],
                "top_n": value["top_n"],
                "csv": value["csv"],
                "calibration": value["calibration"],
                "trade_plan_note": value["trade_plan_note"],
            }
            for key, value in trade_horizon_report["rankings"].items()
        },
    }
    print("INDEPENDENT TRADE-HORIZON RANKINGS:", json.dumps(
        report["summary"]["trade_horizon_rankings"], ensure_ascii=False
    ), flush=True)

    if os.getenv("SCANNER_INLINE_REPORTS", "0").strip().lower() in {"1", "true", "yes"}:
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
        stock_chart_report = generate_chart_pack(
            stock_chart_candidates, horizon_history_cache,
            REPORT_DIR / "charts" / "stocks", "stock",
            progress_callback=lambda kind, done, total, symbol: _write_scan_progress(
                f"{kind}_chart_generation", completed=done, total=total, last_symbol=symbol
            ),
        )
        report["summary"]["stock_chart_report"] = stock_chart_report
        print("STOCK CHART PACK:", json.dumps({
            "requested": len(stock_chart_candidates),
            "generated": stock_chart_report["charts_generated"],
            "failed": stock_chart_report["charts_failed"],
            "manifest": stock_chart_report["manifest_json"],
        }, ensure_ascii=False), flush=True)
    
        # Build a separate investor-ready top-20 package from fresh validated
        # daily histories. The compact 120-session ranking cache is insufficient
        # for multi-year weekly/monthly technical context.
        investor_chart_history_cache = {}
        investor_history_errors = []
        investor_candidates = candidate_lists.get("lists", {}).get("top_20_stocks", [])[:TOP_N]
        for candidate in investor_candidates:
            code = str(candidate.get("ins_code", "")).strip()
            symbol = str(candidate.get("symbol", code))
            if not code:
                investor_history_errors.append({"symbol": symbol, "error": "missing_ins_code"})
                continue
            try:
                print(f"INVESTOR_CHART_HISTORY_START: {symbol}", flush=True)
                raw_history = get_daily_history(code, pause=0, preserve_invalid=True)
                valid_history, history_audit = prepare_valid_history(raw_history)
                if len(valid_history) >= MIN_HISTORY:
                    investor_chart_history_cache[code] = calculate_indicators(valid_history)
                else:
                    investor_history_errors.append({
                        "symbol": symbol, "records": int(len(valid_history)),
                        "error": "insufficient_valid_history",
                    })
            except Exception as exc:
                investor_history_errors.append({
                    "symbol": symbol, "error": f"{type(exc).__name__}: {exc}",
                })
            finally:
                print(f"INVESTOR_CHART_HISTORY_END: {symbol}", flush=True)
    
        report["summary"]["investor_chart_history_recovery"] = {
            "requested": len(investor_candidates),
            "recovered": len(investor_chart_history_cache),
            "unavailable": len(investor_history_errors),
            "errors": investor_history_errors,
        }
        print("INVESTOR_CHART_HISTORY_RECOVERY:", json.dumps(
            report["summary"]["investor_chart_history_recovery"], ensure_ascii=False
        ), flush=True)
    
        investor_pack = generate_investor_pack(
            investor_candidates, investor_chart_history_cache, REPORT_DIR
        )
        investor_pdf = generate_investor_pdf(REPORT_DIR)
        investor_pack["pdf_report"] = investor_pdf
        report["summary"]["investor_pack"] = investor_pack
        print("INVESTOR PRESENTATION PACK:", json.dumps(
            investor_pack, ensure_ascii=False
        ), flush=True)
        narrative_path = REPORT_DIR / "investor_stock_paragraphs.md"
        if narrative_path.exists():
            print("\\nDETAILED TECHNICAL RATIONALE — TOP 20", flush=True)
            print(narrative_path.read_text(encoding="utf-8"), flush=True)
        else:
            print("DETAILED TECHNICAL RATIONALE UNAVAILABLE", flush=True)
    
    
    else:
        report["summary"]["stock_chart_report"] = {"status": "deferred_to_optional_report_workflow", "charts_generated": 0, "charts_failed": 0}
        report["summary"]["investor_pack"] = {"status": "deferred_to_optional_report_workflow", "charts_expected": 0}
        print("INVESTOR_REPORT_DEFERRED: generated by the independent investor-report workflow", flush=True)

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
    # Rights (yVal=301) have a dedicated diagnostic pipeline. They are never
    # mixed into common-stock scores, candidate lists, or investor packs.
    rights_universe = all_instruments[
        pd.to_numeric(all_instruments["yVal"], errors="coerce") == RIGHTS_YVAL
    ].copy().reset_index(drop=True)
    rights_frame = scan_rights_universe(
        rights_universe, benchmark_histories, corporate_action_index
    )
    rights_summary = _write_rights_reports(rights_frame)
    report["summary"]["rights_scan"] = rights_summary
    (REPORT_DIR / "scan_summary.json").write_text(
        json.dumps(report["summary"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("RIGHTS SCAN SUMMARY:", json.dumps(rights_summary, ensure_ascii=False), flush=True)

    fund_scan_started = time.perf_counter()
    _write_scan_progress("fund_scan_start", funds=len(funds))
    print("Scanning fund units separately (yVal=303)...", flush=True)
    fund_frame = scan_fund_universe(funds)
    fund_report = _write_fund_reports(fund_frame)
    fund_summary = fund_report["summary"]

    if os.getenv("SCANNER_INLINE_REPORTS", "0").strip().lower() in {"1", "true", "yes"}:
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
    else:
        fund_chart_report = {"status": "deferred_to_optional_report_workflow", "charts_generated": 0, "charts_failed": 0}
        fund_summary["chart_report"] = fund_chart_report
        (REPORT_DIR / "fund_summary.json").write_text(json.dumps(fund_summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print("FUND_CHARTS_DEFERRED: core fund scan is complete", flush=True)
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
    print("This release scores common stocks (yVal=300) and investment units (yVal=303) separately; rights (yVal=301) scoring remains next.")
    print("This ranking is a technical screen, not a buy order or guarantee.")


if __name__ == "__main__":
    # CPython faulthandler remains enabled by the workflow's -X faulthandler
    # flag. Avoid a repeating watchdog thread during long pandas/numpy scans;
    # the previous 300-second dump coincided with a native segmentation fault.
    main()
# CI trigger marker: request a fresh full-market regression scan for the current PR head.
