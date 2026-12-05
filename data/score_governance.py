"""Fail-closed governance for research scores used in candidate promotion.

Approval is based on same-date, cross-sectional holdout diagnostics because the
scanner ranks symbols against one another on each session. Pooled correlations
and absolute score buckets remain descriptive only. This gate is not probability
calibration or proof of strategy profitability.
"""
from __future__ import annotations

import math


REQUIRED_HORIZONS = (5, 10, 20)


def evaluate_score_governance(
    temporal_summary: list[dict] | None,
    temporal_buckets: list[dict] | None = None,
    *,
    validation_audit: dict | None = None,
    data_errors: int = 0,
    min_test_observations: int = 300,
    min_cross_sectional_dates: int = 30,
    min_spearman: float = 0.02,
    min_positive_day_fraction: float = 0.55,
) -> dict:
    """Approve research ranking only if both scores pass each holdout horizon.

    For every horizon, require sufficient observations and same-date samples,
    positive mean daily cross-sectional Spearman association for both scores,
    positive association on a majority of dates, and a positive top-minus-bottom
    composite-score quintile return spread. Missing evidence fails closed.
    No score weights are fitted here.
    """
    summary_rows = temporal_summary if isinstance(temporal_summary, list) else []
    test_rows = {
        int(row.get("horizon_sessions")): row
        for row in summary_rows
        if isinstance(row, dict) and row.get("partition") == "test"
        and row.get("horizon_sessions") is not None
    }
    diagnostics = []
    failures = []
    audit = validation_audit if isinstance(validation_audit, dict) else {}
    embargo_verified = audit.get("embargo_verified") is True
    if not embargo_verified:
        failures.append("holdout_embargo_not_verified")
    try:
        data_error_count = int(data_errors)
    except (TypeError, ValueError, OverflowError):
        data_error_count = 1
    if data_error_count != 0:
        failures.append(f"backtest_data_errors_{data_error_count}")

    for horizon in REQUIRED_HORIZONS:
        row = test_rows.get(horizon)
        if row is None:
            failures.append(f"missing_test_horizon_{horizon}")
            diagnostics.append({"horizon_sessions": horizon, "status": "missing"})
            continue

        observations = _int(row.get("observations"))
        cross_dates = _int(row.get("cross_sectional_dates"))
        composite_corr = _finite(row.get("cross_sectional_composite_spearman_mean"))
        composite_positive = _finite(row.get("cross_sectional_composite_positive_day_fraction"))
        technical_corr = _finite(row.get("cross_sectional_technical_spearman_mean"))
        technical_positive = _finite(row.get("cross_sectional_technical_positive_day_fraction"))
        top_bottom_spread = _finite(row.get("cross_sectional_top_bottom_return_spread_pct"))

        checks = {
            "observations_sufficient": observations >= min_test_observations,
            "cross_sectional_dates_sufficient": cross_dates >= min_cross_sectional_dates,
            "composite_cross_sectional_association_positive": composite_corr is not None and composite_corr >= min_spearman,
            "composite_positive_on_majority_of_dates": composite_positive is not None and composite_positive >= min_positive_day_fraction,
            "technical_cross_sectional_association_positive": technical_corr is not None and technical_corr >= min_spearman,
            "technical_positive_on_majority_of_dates": technical_positive is not None and technical_positive >= min_positive_day_fraction,
            "composite_top_bottom_spread_positive": top_bottom_spread is not None and top_bottom_spread > 0,
        }
        failed_checks = [name for name, passed in checks.items() if not passed]
        failures.extend(f"h{horizon}_{name}" for name in failed_checks)
        diagnostics.append({
            "horizon_sessions": horizon,
            "status": "passed" if not failed_checks else "failed",
            "observations": observations,
            "cross_sectional_dates": cross_dates,
            "cross_sectional_composite_spearman_mean": composite_corr,
            "cross_sectional_composite_positive_day_fraction": composite_positive,
            "cross_sectional_technical_spearman_mean": technical_corr,
            "cross_sectional_technical_positive_day_fraction": technical_positive,
            "cross_sectional_top_bottom_return_spread_pct": top_bottom_spread,
            "checks": checks,
        })

    approved = not failures and len(diagnostics) == len(REQUIRED_HORIZONS)
    return {
        "status": "approved_for_research_ranking" if approved else "not_approved",
        "entry_review_enabled": False,
        "research_ranking_gate_passed": bool(approved),
        "probability_calibration": "not_performed",
        "strategy_profitability_approval": False,
        "holdout_embargo_verified": bool(embargo_verified),
        "backtest_data_error_count": data_error_count,
        "method": "chronological_exit_embargoed_holdout; same-date cross-sectional Spearman; positive-date consistency; top-minus-bottom score quintile spread; no weight fitting",
        "thresholds": {
            "required_horizons_sessions": list(REQUIRED_HORIZONS),
            "minimum_test_observations_per_horizon": int(min_test_observations),
            "minimum_cross_sectional_dates_per_horizon": int(min_cross_sectional_dates),
            "minimum_mean_daily_spearman_per_score": float(min_spearman),
            "minimum_positive_daily_fraction_per_score": float(min_positive_day_fraction),
            "minimum_top_bottom_composite_quintile_spread_pct": 0.0,
            "maximum_backtest_data_errors": 0,
            "holdout_embargo_required": True,
        },
        "horizons": diagnostics,
        "failure_reasons": failures,
        "interpretation": (
            "Cross-sectional ranking diagnostics passed; this does not enable entry review or establish a profitable strategy."
            if approved else
            "Fail-closed: do not promote candidates to entry review. Keep scores as uncalibrated research diagnostics."
        ),
    }


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
