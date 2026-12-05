"""Independent, transparent rankings for the requested 1-2 week and 3-6 month horizons.

Scores are bounded diagnostics, not calibrated probabilities or buy signals.
Existing daily trade plans are attached as references and are not relabelled as
horizon-specific plans.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

HORIZONS = (
    {
        "key": "short_term_1_2w",
        "label": "کوتاه‌مدت (۱ تا ۲ هفته)",
        "window": 10,
        "minimum": 5,
        "momentum_bars": 5,
        "sma_specs": ((5, 0.60, 0.020), (10, 0.40, 0.035)),
    },
    {
        "key": "medium_term_3_6m",
        "label": "میان‌مدت (۳ تا ۶ ماه)",
        "window": 120,
        "minimum": 60,
        "momentum_bars": 20,
        "sma_specs": ((10, 0.15, 0.035), (20, 0.25, 0.060),
                      (50, 0.30, 0.100), (100, 0.30, 0.160)),
    },
)

TOP_N = 20


def _finite(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def score_horizon(history: pd.DataFrame, spec: dict, include_volume: bool = True) -> dict:
    """Score one history window using price-vs-SMA, momentum and optional volume."""
    if not isinstance(history, pd.DataFrame) or history.empty or "close" not in history:
        return {"status": "no_history", "score": None, "bars": 0, "coverage_pct": 0.0}

    frame = history.copy()
    if "date" in frame:
        frame = frame.sort_values("date", kind="stable")
    frame = frame.tail(int(spec["window"])).copy()
    close = pd.to_numeric(frame["close"], errors="coerce")
    close = close.where(close > 0).dropna()
    count = len(close)
    if count < int(spec["minimum"]):
        return {
            "status": "insufficient_history", "score": None,
            "bars": int(count), "coverage_pct": 0.0,
            "required_bars": int(spec["minimum"]),
        }

    last = float(close.iloc[-1])
    trend_components = []
    trend_checks = []
    for period, weight, scale in spec["sma_specs"]:
        if count < period:
            continue
        average = _finite(close.rolling(period, min_periods=period).mean().iloc[-1])
        if average is None or average <= 0:
            continue
        spread = last / average - 1.0
        component = 50.0 + 50.0 * float(np.tanh(spread / scale))
        trend_components.append((float(weight), component))
        trend_checks.append({
            "sma_period": int(period),
            "close_vs_sma_pct": round(spread * 100, 3),
            "component_score": round(component, 2),
        })

    if not trend_components:
        return {"status": "insufficient_history", "score": None,
                "bars": int(count), "coverage_pct": 0.0}

    trend_weight = sum(weight for weight, _ in trend_components)
    trend_score = sum(weight * value for weight, value in trend_components) / trend_weight
    momentum_bars = min(int(spec["momentum_bars"]), count - 1)
    prior = float(close.iloc[-1 - momentum_bars])
    momentum_return = last / prior - 1.0 if prior > 0 else 0.0
    momentum_scale = 0.06 if spec["window"] > 10 else 0.025
    momentum_score = 50.0 + 50.0 * float(np.tanh(momentum_return / momentum_scale))

    returns = close.pct_change().replace([np.inf, -np.inf], np.nan).dropna()
    annualized_volatility = (
        float(returns.std(ddof=0) * np.sqrt(252) * 100) if len(returns) >= 2 else None
    )

    volume_ratio = None
    volume_score = None
    if include_volume and "volume" in frame:
        volume = pd.to_numeric(frame["volume"], errors="coerce").clip(lower=0)
        recent_volume = _finite(volume.iloc[-1])
        median_volume = _finite(volume.tail(min(20, len(volume))).median())
        if recent_volume is not None and median_volume is not None and median_volume > 0:
            volume_ratio = recent_volume / median_volume
            volume_score = 50.0 + 50.0 * float(np.tanh(np.log(max(volume_ratio, 1e-9)) / 0.8))

    # Missing volume evidence is excluded and the remaining weights are renormalized.
    components = [(0.60, trend_score), (0.30, momentum_score)]
    if volume_score is not None:
        components.append((0.10, volume_score))
    available_weight = sum(weight for weight, _ in components)
    score = sum(weight * value for weight, value in components) / available_weight
    coverage = available_weight * 100.0

    return {
        "status": "diagnostic",
        "score": round(float(score), 2),
        "coverage_pct": round(float(coverage), 1),
        "bars": int(count),
        "window_bars": int(spec["window"]),
        "momentum_bars": int(momentum_bars),
        "momentum_return_pct": round(momentum_return * 100, 3),
        "trend_score": round(float(trend_score), 2),
        "momentum_score": round(float(momentum_score), 2),
        "volume_score": round(float(volume_score), 2) if volume_score is not None else None,
        "volume_ratio": round(float(volume_ratio), 3) if volume_ratio is not None else None,
        "volume_evidence_status": (
            "included_verified" if volume_score is not None and include_volume
            else "excluded_unverified_or_unavailable"
        ),
        "annualized_volatility_pct": round(annualized_volatility, 2) if annualized_volatility is not None else None,
        "trend_checks": trend_checks,
        "calibration": "uncalibrated_diagnostic_not_probability",
    }


def _trade_plan_fields(value, horizon_specific: bool = False) -> dict:
    if isinstance(value, str) and value.strip():
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            value = None
    if not isinstance(value, dict):
        return {
            "trade_plan_status": "unavailable",
            "trade_plan_json": None,
            "trade_plan_basis": "no_valid_horizon_trade_plan",
        }
    return {
        # Keep the legacy status column for compatibility, but expose both
        # scenarios independently so a waiting pullback is not mistaken for
        # an unavailable breakout setup.
        "trade_plan_status": value.get("pullback_entry_status", "reference_only"),
        "pullback_entry_status": value.get("pullback_entry_status", "unavailable"),
        "breakout_status": value.get("breakout_status", "unavailable"),
        "breakout_trigger": _finite(value.get("breakout_trigger")),
        "breakout_retest_zone_low": _finite(value.get("breakout_retest_zone_low")),
        "breakout_retest_zone_high": _finite(value.get("breakout_retest_zone_high")),
        "breakout_stop_loss": _finite(value.get("breakout_stop_loss")),
        "breakout_target_1": _finite(value.get("breakout_target_1")),
        "breakout_target_2": _finite(value.get("breakout_target_2")),
        "breakout_target_3": _finite(value.get("breakout_target_3")),
        "trade_plan_json": json.dumps(value, ensure_ascii=False, sort_keys=True),
        "trade_plan_basis": (
            "horizon_specific_20_or_120_session_support_resistance"
            if horizon_specific else "no_valid_horizon_trade_plan"
        ),
    }


def build_trade_horizon_rankings(
    candidates: pd.DataFrame,
    history_cache: dict,
    report_dir: str | Path,
    top_n: int = TOP_N,
) -> dict:
    """Write independent ranked CSVs for both horizons using all scored symbols."""
    root = Path(report_dir)
    root.mkdir(parents=True, exist_ok=True)
    records = candidates.to_dict("records") if isinstance(candidates, pd.DataFrame) else []
    output = {}

    for spec in HORIZONS:
        rows = []
        for candidate in records:
            code = str(candidate.get("ins_code", "") or "").strip()
            history = history_cache.get(code) if isinstance(history_cache, dict) else None
            verified_volume = str(candidate.get("volume_audit_status", "")).strip().lower() == "verified"
            # Rank all candidates on the same price/trend/momentum basis used
            # by the pre-audit selector. Verified volume is reported separately
            # and remains an execution/data gate; it must not reorder the list
            # after audit selection (which would create a circular shortlist).
            metrics = score_horizon(history, spec, include_volume=False)
            volume_metrics = (
                score_horizon(history, spec, include_volume=True)
                if verified_volume else None
            )
            horizon_plans = candidate.get("trade_plan_by_horizon")
            horizon_plan = (
                horizon_plans.get(spec["key"])
                if isinstance(horizon_plans, dict) else None
            )
            # Never substitute the shared 20-session plan when a horizon-specific
            # plan is absent. A missing plan must remain unavailable, not acquire
            # misleading entry/stop/target levels from another horizon.
            plan = _trade_plan_fields(
                horizon_plan if isinstance(horizon_plan, dict) else None,
                horizon_specific=True,
            )
            rows.append({
                "symbol": str(candidate.get("symbol", code)),
                "ins_code": code,
                "horizon": spec["key"],
                "horizon_label": spec["label"],
                "horizon_score": metrics.get("score"),
                "score_coverage_pct": metrics.get("coverage_pct"),
                "status": metrics.get("status"),
                "bars": metrics.get("bars"),
                "momentum_return_pct": metrics.get("momentum_return_pct"),
                "trend_score": metrics.get("trend_score"),
                "momentum_score": metrics.get("momentum_score"),
                "volume_score": (
                    volume_metrics.get("volume_score")
                    if isinstance(volume_metrics, dict) else None
                ),
                "volume_ratio": (
                    volume_metrics.get("volume_ratio")
                    if isinstance(volume_metrics, dict) else None
                ),
                "volume_evidence_status": (
                    "included_verified"
                    if isinstance(volume_metrics, dict)
                    and volume_metrics.get("volume_score") is not None
                    else "excluded_unverified_or_unavailable"
                ),
                "volume_contribution_applied_to_rank": False,
                "annualized_volatility_pct": metrics.get("annualized_volatility_pct"),
                "technical_score": _finite(candidate.get("score")),
                "available_points": _finite(candidate.get("available_points")),
                "composite_score": _finite(candidate.get("composite_score")),
                "signal_quality_score": _finite(candidate.get("signal_quality_score")),
                "close": _finite(candidate.get("close")),
                **plan,
                "calibration": metrics.get("calibration", "not_scored"),
            })

        ranked = pd.DataFrame(rows)
        if not ranked.empty:
            ranked = ranked[ranked["horizon_score"].notna()].copy()
            ranked = ranked.sort_values(
                ["horizon_score", "score_coverage_pct", "technical_score", "available_points"],
                ascending=[False, False, False, False],
                kind="stable",
                na_position="last",
            ).reset_index(drop=True)
            ranked.insert(0, "rank", range(1, len(ranked) + 1))
        file_path = root / f"{spec['key']}_rankings.csv"
        ranked.head(int(top_n)).to_csv(file_path, index=False, encoding="utf-8-sig")
        output[spec["key"]] = {
            "label": spec["label"],
            "eligible_symbols": int(len(ranked)),
            "top_n": int(min(len(ranked), int(top_n))),
            "csv": str(file_path),
            "candidates": ranked.head(int(top_n)).to_dict("records"),
            "calibration": "uncalibrated_diagnostic_not_probability",
            "trade_plan_note": "Requires an independent 20-session or 120-session plan; missing or invalid horizon plans remain unavailable, with no cross-horizon fallback.",
        }

    summary_path = root / "trade_horizon_rankings.json"
    summary_path.write_text(json.dumps(output, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return {"summary_json": str(summary_path), "rankings": output}
