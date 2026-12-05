"""Fail-closed governance for research scores used in candidate promotion.

A score is not approved merely because a backtest completed. Approval requires
positive, monotonic association with forward net returns in a chronological,
exit-embargoed holdout for every configured horizon. This is a ranking gate,
not probability calibration or a claim of strategy profitability.
"""
from __future__ import annotations

import math


REQUIRED_HORIZONS = (5, 10, 20)
REQUIRED_BUCKETS = ("<50", "50-59.9", "60-69.9", "70-79.9", "80-100")


def evaluate_score_governance(
    temporal_summary: list[dict] | None,
    temporal_buckets: list[dict] | None,
    *,
    min_test_observations: int = 300,
    min_spearman: float = 0.05,
) -> dict:
    """Approve ranking only when both scores pass every holdout horizon.

    Composite score buckets must also show non-decreasing mean net return.
    Missing/insufficient evidence fails closed. No weights are fitted here.
    """
    summary_rows = temporal_summary if isinstance(temporal_summary, list) else []
    bucket_rows = temporal_buckets if isinstance(temporal_buckets, list) else []
    test_rows = {
        int(row.get("horizon_sessions")): row
        for row in summary_rows
        if isinstance(row, dict) and row.get("partition") == "test"
        and row.get("horizon_sessions") is not None
    }
    diagnostics = []
    failures = []

    for horizon in REQUIRED_HORIZONS:
        row = test_rows.get(horizon)
        if row is None:
            failures.append(f"missing_test_horizon_{horizon}")
            diagnostics.append({"horizon_sessions": horizon, "status": "missing"})
            continue

        try:
            observations = int(row.get("observations", 0))
        except (TypeError, ValueError):
            observations = 0
        composite_corr = _finite(row.get("score_return_spearman"))
        technical_corr = _finite(row.get("technical_score_return_spearman"))

        horizon_buckets = {
            str(item.get("score_bucket")): _finite(item.get("mean_net_return_pct"))
            for item in bucket_rows
            if isinstance(item, dict)
            and item.get("partition") == "test"
            and int(item.get("horizon_sessions", -1)) == horizon
        }
        missing_buckets = [name for name in REQUIRED_BUCKETS if horizon_buckets.get(name) is None]
        bucket_values = [horizon_buckets.get(name) for name in REQUIRED_BUCKETS]
        monotonic = (
            not missing_buckets
            and all(bucket_values[index] <= bucket_values[index + 1]
                    for index in range(len(bucket_values) - 1))
        )

        checks = {
            "observations_sufficient": observations >= min_test_observations,
            "composite_association_positive": composite_corr is not None and composite_corr >= min_spearman,
            "technical_association_positive": technical_corr is not None and technical_corr >= min_spearman,
            "composite_bucket_returns_monotonic": bool(monotonic),
        }
        failed_checks = [name for name, passed in checks.items() if not passed]
        failures.extend(f"h{horizon}_{name}" for name in failed_checks)
        diagnostics.append({
            "horizon_sessions": horizon,
            "status": "passed" if not failed_checks else "failed",
            "observations": observations,
            "composite_score_return_spearman": composite_corr,
            "technical_score_return_spearman": technical_corr,
            "composite_bucket_mean_net_returns_pct": horizon_buckets,
            "missing_buckets": missing_buckets,
            "checks": checks,
        })

    approved = not failures and len(diagnostics) == len(REQUIRED_HORIZONS)
    return {
        "status": "approved_for_research_ranking" if approved else "not_approved",
        "entry_review_enabled": bool(approved),
        "probability_calibration": "not_performed",
        "strategy_profitability_approval": False,
        "method": "chronological_exit_embargoed_holdout; positive composite and technical score association; monotonic composite buckets; no weight fitting",
        "thresholds": {
            "required_horizons_sessions": list(REQUIRED_HORIZONS),
            "minimum_test_observations_per_horizon": int(min_test_observations),
            "minimum_spearman_per_score": float(min_spearman),
            "required_composite_score_buckets": list(REQUIRED_BUCKETS),
        },
        "horizons": diagnostics,
        "failure_reasons": failures,
        "interpretation": (
            "Research ranking only; passing does not establish a profitable strategy or a probability of success."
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
