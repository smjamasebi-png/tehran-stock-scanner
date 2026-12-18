"""Chronological holdout diagnostics for pooled walk-forward backtest trades.

This module does not fit weights or claim an unbiased portfolio backtest. It
creates a chronological holdout with an exit-date embargo to reduce overlap
between training and test outcomes, and reports both trade-weighted and
equal-weighted-per-symbol summaries.
"""
from __future__ import annotations

import math
import pandas as pd


REQUIRED_COLUMNS = {
    "signal_date", "entry_date", "exit_date", "horizon_sessions",
    "net_return_pct", "composite_score", "symbol",
}
FAMILY_SCORE_COLUMNS = (
    "family_trend_score",
    "family_momentum_score",
    "family_participation_score",
    "family_trend_strength_score",
)


def chronological_holdout_validation(
    trades: pd.DataFrame,
    *,
    test_fraction: float = 0.30,
    min_unique_dates: int = 10,
) -> dict:
    """Split by signal date; purge training trades whose exits reach the test.

    The test set remains a diagnostic on the supplied shortlist, not a
    point-in-time full-market universe. All rows for one signal date stay in
    the same partition. The training embargo is based on actual exit_date,
    avoiding a fixed calendar-day approximation.
    """
    if not math.isfinite(float(test_fraction)) or not 0.1 <= test_fraction <= 0.5:
        raise ValueError("test_fraction must be between 0.1 and 0.5")
    if trades is None or trades.empty or not REQUIRED_COLUMNS.issubset(trades.columns):
        return {
            "status": "missing_trades_or_columns",
            "summary": [],
            "score_buckets": [],
            "audit": {"input_rows": 0 if trades is None else int(len(trades))},
        }

    data = trades.copy()
    numeric_columns = (
        "signal_date", "entry_date", "exit_date", "horizon_sessions",
        "net_return_pct", "composite_score", "technical_score",
        *FAMILY_SCORE_COLUMNS,
    )
    for column in numeric_columns:
        if column in data.columns:
            data[column] = pd.to_numeric(data[column], errors="coerce")
    data["symbol"] = data["symbol"].astype("string").str.strip()
    data = data.dropna(subset=[
        "signal_date", "entry_date", "exit_date", "horizon_sessions",
        "net_return_pct", "composite_score", "symbol",
    ])
    data = data[(data["symbol"] != "") & (data["symbol"].str.lower() != "nan")]
    data = data[(data["signal_date"] > 0) & (data["entry_date"] > data["signal_date"])
                & (data["exit_date"] >= data["entry_date"])
                & (data["horizon_sessions"] > 0)]
    dates = sorted(data["signal_date"].astype(int).unique().tolist())
    if len(dates) < min_unique_dates:
        return {
            "status": "insufficient_unique_signal_dates",
            "summary": [],
            "score_buckets": [],
            "audit": {
                "input_rows": int(len(trades)),
                "valid_rows": int(len(data)),
                "unique_signal_dates": len(dates),
                "minimum_unique_dates": int(min_unique_dates),
            },
        }

    split_index = int(math.floor(len(dates) * (1.0 - float(test_fraction))))
    split_index = min(max(split_index, 1), len(dates) - 1)
    test_start = int(dates[split_index])
    before = data[data["signal_date"] < test_start].copy()
    test = data[data["signal_date"] >= test_start].copy()
    train = before[before["exit_date"] < test_start].copy()
    purged = before[before["exit_date"] >= test_start].copy()

    # Create an inner chronological validation slice using ONLY the outer
    # training period. The outer test partition is never inspected when
    # forming this split and remains available as a future untouched holdout.
    inner_dates = sorted(train["signal_date"].astype(int).unique().tolist())
    train_fit = train.iloc[0:0].copy()
    train_validation = train.iloc[0:0].copy()
    inner_purged = train.iloc[0:0].copy()
    inner_validation_start = None
    if len(inner_dates) >= min_unique_dates:
        inner_split_index = int(math.floor(len(inner_dates) * 0.70))
        inner_split_index = min(max(inner_split_index, 1), len(inner_dates) - 1)
        inner_validation_start = int(inner_dates[inner_split_index])
        inner_before = train[train["signal_date"] < inner_validation_start].copy()
        train_validation = train[train["signal_date"] >= inner_validation_start].copy()
        train_fit = inner_before[inner_before["exit_date"] < inner_validation_start].copy()
        inner_purged = inner_before[inner_before["exit_date"] >= inner_validation_start].copy()

    summary_rows = []
    bucket_rows = []
    partitions = (
        ("train", train),
        ("train_fit", train_fit),
        ("train_validation", train_validation),
        ("test", test),
    )
    for partition, frame in partitions:
        if frame.empty:
            continue
        for horizon, group in frame.groupby("horizon_sessions", sort=True):
            returns = group["net_return_pct"]
            per_symbol = group.groupby("symbol")["net_return_pct"].mean()
            corr = group[["composite_score", "net_return_pct"]].corr(method="spearman").iloc[0, 1]
            technical_corr = None
            if "technical_score" in group.columns and group["technical_score"].notna().sum() >= 3:
                technical_corr = group[["technical_score", "net_return_pct"]].corr(method="spearman").iloc[0, 1]

            # Candidate ranking is cross-sectional: compare symbols on the same
            # signal date so broad market regimes do not dominate the statistic.
            daily_composite_corrs = []
            daily_technical_corrs = []
            daily_top_bottom_spreads = []
            daily_family_corrs = {column: [] for column in FAMILY_SCORE_COLUMNS if column in group.columns}
            for _, date_group in group.groupby("signal_date", sort=True):
                daily = date_group.dropna(subset=["composite_score", "net_return_pct"]).copy()
                if daily["symbol"].nunique() < 10:
                    continue
                daily_corr = daily[["composite_score", "net_return_pct"]].corr(method="spearman").iloc[0, 1]
                if pd.notna(daily_corr):
                    daily_composite_corrs.append(float(daily_corr))
                if "technical_score" in daily.columns:
                    tech_daily = daily.dropna(subset=["technical_score"])
                    if tech_daily["symbol"].nunique() >= 10:
                        tech_corr = tech_daily[["technical_score", "net_return_pct"]].corr(method="spearman").iloc[0, 1]
                        if pd.notna(tech_corr):
                            daily_technical_corrs.append(float(tech_corr))
                # Report each existing score family independently. These are
                # diagnostics only: they never alter weights or entry approval.
                for column, correlations in daily_family_corrs.items():
                    family_daily = date_group.dropna(subset=[column, "net_return_pct"])
                    if family_daily["symbol"].nunique() >= 10:
                        family_corr = family_daily[[column, "net_return_pct"]].corr(method="spearman").iloc[0, 1]
                        if pd.notna(family_corr):
                            correlations.append(float(family_corr))
                # Five equal-count, same-date score groups; top-minus-bottom
                # is a ranking spread, not a probability or strategy return.
                daily["_score_quintile"] = pd.qcut(
                    daily["composite_score"].rank(method="first"),
                    q=5,
                    labels=False,
                )
                top_return = daily.loc[daily["_score_quintile"] == 4, "net_return_pct"].mean()
                bottom_return = daily.loc[daily["_score_quintile"] == 0, "net_return_pct"].mean()
                if pd.notna(top_return) and pd.notna(bottom_return):
                    daily_top_bottom_spreads.append(float(top_return - bottom_return))

            summary_rows.append({
                "partition": partition,
                "horizon_sessions": int(horizon),
                "observations": int(len(group)),
                "symbols": int(group["symbol"].nunique()),
                "mean_net_return_pct": round(float(returns.mean()), 4),
                "median_net_return_pct": round(float(returns.median()), 4),
                "win_rate_pct": round(float((returns > 0).mean() * 100), 2),
                "equal_weight_symbol_mean_net_return_pct": round(float(per_symbol.mean()), 4),
                "median_symbol_mean_net_return_pct": round(float(per_symbol.median()), 4),
                "score_return_spearman": round(float(corr), 4) if pd.notna(corr) else None,
                "technical_score_return_spearman": round(float(technical_corr), 4) if technical_corr is not None and pd.notna(technical_corr) else None,
                "cross_sectional_dates": int(len(daily_composite_corrs)),
                "cross_sectional_composite_spearman_mean": round(float(pd.Series(daily_composite_corrs).mean()), 4) if daily_composite_corrs else None,
                "cross_sectional_composite_spearman_median": round(float(pd.Series(daily_composite_corrs).median()), 4) if daily_composite_corrs else None,
                "cross_sectional_composite_positive_day_fraction": round(float((pd.Series(daily_composite_corrs) > 0).mean()), 4) if daily_composite_corrs else None,
                "cross_sectional_technical_spearman_mean": round(float(pd.Series(daily_technical_corrs).mean()), 4) if daily_technical_corrs else None,
                "cross_sectional_technical_positive_day_fraction": round(float((pd.Series(daily_technical_corrs) > 0).mean()), 4) if daily_technical_corrs else None,
                "cross_sectional_top_bottom_return_spread_pct": round(float(pd.Series(daily_top_bottom_spreads).mean()), 4) if daily_top_bottom_spreads else None,
                **{
                    f"cross_sectional_{column.removeprefix('family_').removesuffix('_score')}_spearman_mean":
                        round(float(pd.Series(values).mean()), 4) if values else None
                    for column, values in daily_family_corrs.items()
                },
                **{
                    f"cross_sectional_{column.removeprefix('family_').removesuffix('_score')}_positive_day_fraction":
                        round(float((pd.Series(values) > 0).mean()), 4) if values else None
                    for column, values in daily_family_corrs.items()
                },
            })
            group = group.copy()
            group["score_bucket"] = pd.cut(
                group["composite_score"],
                bins=[0, 50, 60, 70, 80, 101],
                labels=["<50", "50-59.9", "60-69.9", "70-79.9", "80-100"],
                right=False,
            )
            for bucket, bucket_group in group.groupby("score_bucket", observed=True):
                values = bucket_group["net_return_pct"]
                bucket_rows.append({
                    "partition": partition,
                    "horizon_sessions": int(horizon),
                    "score_bucket": str(bucket),
                    "observations": int(len(bucket_group)),
                    "symbols": int(bucket_group["symbol"].nunique()),
                    "mean_net_return_pct": round(float(values.mean()), 4),
                    "median_net_return_pct": round(float(values.median()), 4),
                    "win_rate_pct": round(float((values > 0).mean() * 100), 2),
                })

    train_max_exit = int(train["exit_date"].max()) if not train.empty else None
    test_min_signal = int(test["signal_date"].min()) if not test.empty else None
    embargo_violations = int((train["exit_date"] >= test_start).sum())
    fit_max_exit = int(train_fit["exit_date"].max()) if not train_fit.empty else None
    validation_min_signal = int(train_validation["signal_date"].min()) if not train_validation.empty else None
    validation_max_signal = int(train_validation["signal_date"].max()) if not train_validation.empty else None
    inner_embargo_violations = int((train_fit["exit_date"] >= inner_validation_start).sum()) if inner_validation_start is not None else 0
    nested_training_validation = {
        "status": "completed" if not train_fit.empty and not train_validation.empty else "insufficient_training_dates",
        "fit_rows_after_exit_embargo": int(len(train_fit)),
        "validation_rows": int(len(train_validation)),
        "purged_fit_rows": int(len(inner_purged)),
        "split_signal_date": inner_validation_start,
        "max_fit_exit_date": fit_max_exit,
        "min_validation_signal_date": validation_min_signal,
        "max_validation_signal_date": validation_max_signal,
        "exit_embargo_violations": inner_embargo_violations,
        "embargo_verified": bool(
            inner_validation_start is not None
            and not train_fit.empty and not train_validation.empty
            and fit_max_exit < validation_min_signal
            and inner_embargo_violations == 0
        ),
        "validation_is_subset_of_outer_train": bool(
            not train_validation.empty
            and (validation_max_signal is not None)
            and validation_max_signal < test_start
        ),
        "purpose": "training-only feature/family diagnostics; do not fit against outer test",
    }
    return {
        "status": "completed" if not train.empty and not test.empty else "incomplete_partition",
        "summary": summary_rows,
        "score_buckets": bucket_rows,
        "audit": {
            "input_rows": int(len(trades)),
            "valid_rows": int(len(data)),
            "unique_signal_dates": len(dates),
            "test_fraction_requested": float(test_fraction),
            "split_signal_date": test_start,
            "train_rows_after_exit_embargo": int(len(train)),
            "test_rows": int(len(test)),
            "purged_training_rows": int(len(purged)),
            "max_train_exit_date": train_max_exit,
            "min_test_signal_date": test_min_signal,
            "train_exit_embargo_violations": embargo_violations,
            "embargo_verified": bool(
                not train.empty and not test.empty
                and train_max_exit < test_min_signal
                and embargo_violations == 0
            ),
            "nested_training_validation": nested_training_validation,
            "embargo_rule": "training exit_date must be strictly earlier than first test signal_date",
            "overlapping_holding_periods_note": "Trades within each partition may still overlap across symbols and dates; this is not a portfolio simulation.",
            "universe_note": "Input comes from the current scanner shortlist and is subject to shortlist and survivorship selection bias.",
            "interpretation": "Descriptive chronological holdout only; do not fit weights or infer win probabilities from this report.",
        },
    }
