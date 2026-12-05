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
    for column in ("signal_date", "entry_date", "exit_date", "horizon_sessions",
                   "net_return_pct", "composite_score", "technical_score"):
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

    summary_rows = []
    bucket_rows = []
    for partition, frame in (("train", train), ("test", test)):
        if frame.empty:
            continue
        for horizon, group in frame.groupby("horizon_sessions", sort=True):
            returns = group["net_return_pct"]
            per_symbol = group.groupby("symbol")["net_return_pct"].mean()
            corr = group[["composite_score", "net_return_pct"]].corr(method="spearman").iloc[0, 1]
            technical_corr = None
            if "technical_score" in group.columns and group["technical_score"].notna().sum() >= 3:
                technical_corr = group[["technical_score", "net_return_pct"]].corr(method="spearman").iloc[0, 1]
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
            "embargo_rule": "training exit_date must be strictly earlier than first test signal_date",
            "overlapping_holding_periods_note": "Trades within each partition may still overlap across symbols and dates; this is not a portfolio simulation.",
            "universe_note": "Input comes from the current scanner shortlist and is subject to shortlist and survivorship selection bias.",
            "interpretation": "Descriptive chronological holdout only; do not fit weights or infer win probabilities from this report.",
        },
    }
