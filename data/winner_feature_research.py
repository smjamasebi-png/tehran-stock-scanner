"""Point-in-time research on technical features preceding relative winners.

This module is diagnostic only. It never changes live technical scores, weights,
candidate ranks, or entry eligibility. A "winner" is defined cross-sectionally
within each signal date and forward horizon, not by looking at future prices
when constructing the feature snapshot.
"""
from __future__ import annotations

import math
import pandas as pd

DEFAULT_RESEARCH_HORIZONS = (5, 10, 20, 60, 120)


def technical_feature_columns(technical: dict) -> dict:
    """Flatten normalized 0..1 technical component grades for event research."""
    components = technical.get("components", {}) if isinstance(technical, dict) else {}
    result = {}
    if not isinstance(components, dict):
        return result
    for name, value in components.items():
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(number):
            result[f"feature_{name}"] = number
    return result


def _build_replication_candidates(
    rows: list[dict],
    required_horizons: list[int],
    *,
    min_observations: int = 200,
    min_cross_sectional_dates: int = 20,
    min_support_horizons: int = 3,
    min_directional_day_fraction: float = 0.55,
) -> list[dict]:
    """Identify features worth a fresh replication, never live-score promotion.

    A horizon qualifies only when sample size, daily rank association, feature
    quintile return spread, direct winner/loser feature difference, and their
    day-level directional consistency all agree. A feature must qualify in at
    least three required horizons in the same direction.
    """
    by_feature: dict[str, list[dict]] = {}
    for row in rows:
        by_feature.setdefault(str(row.get("feature", "")), []).append(row)

    candidates = []
    for feature, feature_rows in by_feature.items():
        qualifying: dict[str, list[dict]] = {"positive": [], "inverse": []}
        for row in feature_rows:
            if row.get("status") != "descriptive_sample_sufficient":
                continue
            observations = int(row.get("observations") or 0)
            dates = int(row.get("cross_sectional_dates") or 0)
            ic = row.get("mean_daily_spearman_feature_return")
            spread = row.get("mean_top_minus_bottom_feature_quintile_return_pct")
            winner_difference = row.get("mean_winner_minus_loser_feature_value")
            positive_ic_days = row.get("positive_spearman_day_fraction")
            positive_spread_days = row.get("positive_spread_day_fraction")
            values = (ic, spread, winner_difference, positive_ic_days, positive_spread_days)
            try:
                ic, spread, winner_difference, positive_ic_days, positive_spread_days = (
                    float(value) for value in values
                )
            except (TypeError, ValueError, OverflowError):
                continue
            if not all(math.isfinite(value) for value in (
                ic, spread, winner_difference, positive_ic_days, positive_spread_days
            )):
                continue
            if observations < min_observations or dates < min_cross_sectional_dates:
                continue
            if (ic >= 0.02 and spread > 0 and winner_difference > 0
                    and positive_ic_days >= min_directional_day_fraction
                    and positive_spread_days >= min_directional_day_fraction):
                qualifying["positive"].append(row)
            elif (ic <= -0.02 and spread < 0 and winner_difference < 0
                    and positive_ic_days <= 1.0 - min_directional_day_fraction
                    and positive_spread_days <= 1.0 - min_directional_day_fraction):
                qualifying["inverse"].append(row)

        for direction, matched in qualifying.items():
            horizons = sorted({int(row["horizon_sessions"]) for row in matched})
            if len(horizons) < min_support_horizons:
                continue
            candidates.append({
                "feature": feature,
                "predictive_direction": direction,
                "status": "replication_candidate_only",
                "supporting_horizons": horizons,
                "supporting_horizon_count": len(horizons),
                "median_mean_daily_spearman": round(
                    sorted(float(row["mean_daily_spearman_feature_return"]) for row in matched)[len(matched) // 2], 4
                ),
                "median_top_minus_bottom_feature_quintile_return_pct": round(
                    sorted(float(row["mean_top_minus_bottom_feature_quintile_return_pct"]) for row in matched)[len(matched) // 2], 4
                ),
                "minimum_directional_ic_day_fraction": round(
                    min(
                        float(row["positive_spearman_day_fraction"])
                        if direction == "positive"
                        else 1.0 - float(row["positive_spearman_day_fraction"])
                        for row in matched
                    ), 4
                ),
                "live_score_affected": False,
                "weight_change_approved": False,
            })
    return sorted(
        candidates,
        key=lambda item: (
            -item["supporting_horizon_count"],
            -abs(item["median_mean_daily_spearman"]),
            item["feature"],
        ),
    )


def summarize_winner_feature_associations(
    trades: pd.DataFrame | None,
    *,
    test_start_signal_date: int | None,
    min_observations: int = 30,
    min_cross_sectional_dates: int = 10,
    min_symbols_per_date: int = 10,
    universe_description: str = "current scanner shortlist",
    required_horizons: tuple[int, ...] | None = None,
) -> dict:
    """Compare feature ranks with forward returns on an untouched test period.

    For each horizon and signal date, the top/bottom feature quintiles are
    compared. All features are known at signal close; returns begin at next
    session open in the upstream backtest. This is association analysis, not
    causal inference, probability calibration, or weight fitting.
    """
    if trades is None or trades.empty or test_start_signal_date is None:
        return {"status": "insufficient_data", "rows": [], "audit": {
            "reason": "missing_trades_or_test_boundary",
            "test_start_signal_date": test_start_signal_date,
        }}
    required = {"signal_date", "horizon_sessions", "net_return_pct", "symbol"}
    if not required.issubset(trades.columns):
        return {"status": "missing_columns", "rows": [], "audit": {
            "missing_columns": sorted(required - set(trades.columns)),
        }}
    feature_columns = sorted(column for column in trades.columns
                             if str(column).startswith("feature_"))
    if not feature_columns:
        return {"status": "missing_feature_snapshots", "rows": [], "audit": {
            "feature_columns": 0,
        }}

    data = trades.copy()
    for column in ("signal_date", "horizon_sessions", "net_return_pct", *feature_columns):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data["symbol"] = data["symbol"].astype("string").str.strip()
    data = data.dropna(subset=["signal_date", "horizon_sessions", "net_return_pct"])
    data = data[(data["signal_date"] >= int(test_start_signal_date))
                & data["symbol"].notna() & data["symbol"].ne("")]
    raw_test_rows = int(len(data))

    # A symbol is one cross-sectional observation per signal date and horizon.
    # Multiple confirmed patterns/signals for the same symbol must not give it
    # extra weight in the winner/loser ranking. Average its realized returns and
    # point-in-time feature snapshots before any cross-sectional statistics.
    aggregation = {"net_return_pct": "mean"}
    aggregation.update({column: "mean" for column in feature_columns})
    data = (
        data.groupby(
            ["signal_date", "horizon_sessions", "symbol"],
            as_index=False,
            sort=True,
        )
        .agg(aggregation)
    )
    collapsed_duplicate_rows = raw_test_rows - int(len(data))
    rows = []
    audit_horizons = []
    for horizon, horizon_data in data.groupby("horizon_sessions", sort=True):
        horizon_data = horizon_data.copy()
        dates = sorted(horizon_data["signal_date"].astype(int).unique().tolist())
        audit_horizons.append({
            "horizon_sessions": int(horizon),
            "observations": int(len(horizon_data)),
            "cross_sectional_dates": len(dates),
        })
        for feature in feature_columns:
            valid = horizon_data.dropna(subset=[feature]).copy()
            daily_spearman = []
            daily_spreads = []
            top_feature_values = []
            bottom_feature_values = []
            winner_feature_values = []
            loser_feature_values = []
            winner_loser_feature_differences = []
            for _, day in valid.groupby("signal_date", sort=True):
                if day["symbol"].nunique() < min_symbols_per_date:
                    continue
                if day[feature].nunique() < 2:
                    continue
                rank = day[feature].rank(method="average", pct=True)
                top = day[rank > 0.80]
                bottom = day[rank <= 0.20]
                if top.empty or bottom.empty:
                    continue
                # Directly describe winners vs losers: rank realized forward
                # returns within the same date/horizon, then compare feature
                # values known at signal time.
                return_rank = day["net_return_pct"].rank(method="average", pct=True)
                winners = day[return_rank > 0.80]
                losers = day[return_rank <= 0.20]
                if not winners.empty and not losers.empty:
                    winner_mean = float(winners[feature].mean())
                    loser_mean = float(losers[feature].mean())
                    winner_feature_values.extend(winners[feature].astype(float).tolist())
                    loser_feature_values.extend(losers[feature].astype(float).tolist())
                    winner_loser_feature_differences.append(winner_mean - loser_mean)
                top_return = float(top["net_return_pct"].mean())
                bottom_return = float(bottom["net_return_pct"].mean())
                daily_spreads.append(top_return - bottom_return)
                top_feature_values.extend(top[feature].astype(float).tolist())
                bottom_feature_values.extend(bottom[feature].astype(float).tolist())
                corr = day[[feature, "net_return_pct"]].corr(method="spearman").iloc[0, 1]
                if pd.notna(corr):
                    daily_spearman.append(float(corr))
            pooled_corr = valid[[feature, "net_return_pct"]].corr(method="spearman").iloc[0, 1] if len(valid) >= 3 and valid[feature].nunique() > 1 else None
            enough = (len(valid) >= min_observations
                      and len(daily_spreads) >= min_cross_sectional_dates)
            rows.append({
                "horizon_sessions": int(horizon),
                "feature": feature.removeprefix("feature_"),
                "observations": int(len(valid)),
                "cross_sectional_dates": len(daily_spreads),
                "status": "descriptive_sample_sufficient" if enough else "insufficient_sample",
                "pooled_spearman_feature_return": round(float(pooled_corr), 4) if pooled_corr is not None and pd.notna(pooled_corr) else None,
                "mean_daily_spearman_feature_return": round(sum(daily_spearman) / len(daily_spearman), 4) if daily_spearman else None,
                "positive_spearman_day_fraction": round(sum(value > 0 for value in daily_spearman) / len(daily_spearman), 4) if daily_spearman else None,
                "mean_top_minus_bottom_feature_quintile_return_pct": round(sum(daily_spreads) / len(daily_spreads), 4) if daily_spreads else None,
                "positive_spread_day_fraction": round(sum(value > 0 for value in daily_spreads) / len(daily_spreads), 4) if daily_spreads else None,
                "mean_feature_top_quintile": round(sum(top_feature_values) / len(top_feature_values), 4) if top_feature_values else None,
                "mean_feature_bottom_quintile": round(sum(bottom_feature_values) / len(bottom_feature_values), 4) if bottom_feature_values else None,
                "mean_feature_in_forward_winners": round(sum(winner_feature_values) / len(winner_feature_values), 4) if winner_feature_values else None,
                "mean_feature_in_forward_losers": round(sum(loser_feature_values) / len(loser_feature_values), 4) if loser_feature_values else None,
                "mean_winner_minus_loser_feature_value": round(sum(winner_loser_feature_differences) / len(winner_loser_feature_differences), 4) if winner_loser_feature_differences else None,
                "positive_winner_feature_difference_day_fraction": round(sum(value > 0 for value in winner_loser_feature_differences) / len(winner_loser_feature_differences), 4) if winner_loser_feature_differences else None,
            })
    sufficient = [row for row in rows if row["status"] == "descriptive_sample_sufficient"]
    observed_horizons = sorted({int(value) for value in data["horizon_sessions"].dropna().tolist()})
    required = sorted({int(value) for value in (
        required_horizons if required_horizons is not None else observed_horizons
    )})
    sufficient_horizons = sorted({
        int(row["horizon_sessions"]) for row in sufficient
    })
    missing_horizons = sorted(set(required) - set(observed_horizons))
    insufficient_horizons = sorted(set(required) - set(sufficient_horizons) - set(missing_horizons))
    all_required_horizons_sufficient = bool(required) and not missing_horizons and not insufficient_horizons
    if all_required_horizons_sufficient:
        overall_status = "completed_descriptive_only"
    elif sufficient_horizons:
        overall_status = "partial_horizon_evidence"
    else:
        overall_status = "insufficient_sample"
    replication_candidates = _build_replication_candidates(rows, required)
    return {
        "status": overall_status,
        "rows": rows,
        "replication_candidates": replication_candidates,
        "replication_candidate_policy": {
            "minimum_supporting_horizons": 3,
            "minimum_observations_per_horizon": 200,
            "minimum_cross_sectional_dates_per_horizon": 20,
            "minimum_absolute_mean_daily_spearman": 0.02,
            "minimum_directional_day_fraction": 0.55,
            "requires_agreement_between_rank_ic_quintile_spread_and_direct_winner_loser_feature_difference": True,
            "interpretation": "research shortlist for a fresh independent replication only; not a score-weight, rank, entry, or probability approval",
        },
        "audit": {
            "test_start_signal_date": int(test_start_signal_date),
            "input_test_rows": raw_test_rows,
            "symbol_date_horizon_observations": int(len(data)),
            "duplicate_signal_rows_collapsed": int(collapsed_duplicate_rows),
            "cross_sectional_unit": "one averaged observation per symbol, signal date, and horizon",
            "feature_columns": len(feature_columns),
            "minimum_observations": int(min_observations),
            "minimum_cross_sectional_dates": int(min_cross_sectional_dates),
            "minimum_symbols_per_date": int(min_symbols_per_date),
            "universe_description": str(universe_description),
            "horizons": audit_horizons,
            "required_horizons": required,
            "sufficient_horizons": sufficient_horizons,
            "missing_horizons": missing_horizons,
            "insufficient_horizons": insufficient_horizons,
            "all_required_horizons_sufficient": all_required_horizons_sufficient,
            "sufficient_feature_horizon_pairs": len(sufficient),
            "weight_fitting_performed": False,
            "live_score_affected": False,
            "winner_definition": "within each signal date and horizon, forward winners are the strict upper return quintile and losers the lower return quintile; their point-in-time feature values are compared. Separately, feature-ranked upper/lower quintiles are compared by next-session-open forward net returns.",
            "limitations": [
                f"Research universe: {universe_description}; results may contain survivorship and selection bias.",
                "Historical corporate-action adjustment and canceled/block-trade volume are not fully certified.",
                "Feature associations are descriptive and do not establish causality or a calibrated win probability.",
                "No score weights, candidate ranks, or entry decisions are changed.",
            ],
        },
    }
