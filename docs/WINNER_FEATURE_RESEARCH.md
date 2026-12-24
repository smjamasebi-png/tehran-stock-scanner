# Technical winner/loser feature research

## Purpose and safety boundary

This research asks whether normalized technical component grades known at signal close are associated with stronger subsequent returns. It is descriptive research, not causal inference, a probability of profit, or a production buy signal.

It must not change live technical-score weights, signal-quality formulas, candidate ranks, entry gates, or order eligibility. Any future scoring change requires adequate independent samples, consistency across horizons and market regimes, a fresh untouched holdout, and separate approval.

## Two separate research pipelines

### 1. Shortlist walk-forward backtest

`run_backtest.py` uses the selected stock/fund backtest candidates and writes:

- `reports/winner_technical_feature_research.json`
- `reports/winner_technical_feature_associations.csv`

This stream is shortlist-based. It is exposed to shortlist selection bias and must not be described as a full-universe study. It now uses the shared 5, 10, 20, 60 and 120 session horizons (approximately 1 week, 1–2 weeks, 1 month, 3 months and 6 months), so medium-term winner/loser associations are measured separately rather than inferred from short horizons.

### 2. Full-current-universe technical validation

`run_universe_validation.py` evaluates all regular common stocks in the latest MarketWatch snapshot, subject to sufficient daily history and a ready technical score. Its chronological holdout winner/loser analysis writes:

- `reports/technical_universe_winner_feature_research.json`
- `reports/technical_universe_winner_feature_research.csv`

The main workflow runs this independent validation only after a successful core scan (and on the after-close schedule for scheduled runs). The latest core scanner attempt failed during MarketWatch acquisition, so no fresh full-universe validation or empirical winner report is currently available.

This is a full *current-constituent* test, not a reconstructed historical point-in-time universe. Survivorship bias remains.

## Forward horizons

The full-current-universe validation evaluates **5, 10, 20, 60 and 120 trading sessions**:
- 5 sessions: approximately one week.
- 10 sessions: approximately 1–2 weeks.
- 20 sessions: approximately one month.
- 60 sessions: approximately three months.
- 120 sessions: approximately six months.

The independent score-governance gate now requires all five holdout horizons to be present and pass its predeclared directional thresholds. A missing or weak long horizon fails closed. Even a directional pass cannot enable entry review while the historical universe is not point-in-time reconstructed.

## Method

- Feature snapshots are flattened from the normalized 0–1 technical component grades known at signal close.
- The chronological holdout boundary comes from the backtest validation split. No pre-holdout observations are used for reported winner-feature associations.
- Forward returns begin at the next session's open.
- Cross-sectional comparisons are made separately for each signal date and forward horizon.
- The analysis compares feature-ranked top/bottom quintile returns and directly compares the feature values observed in future-return winners and losers.
- Repeated signals for the same symbol/date/horizon are collapsed to one averaged observation, preventing a frequently-signaled symbol from receiving extra weight.
- Upper quintile uses percentile rank strictly greater than 0.80; lower quintile uses rank less than or equal to 0.20.
- A daily cross-section requires at least 10 distinct symbols. Minimum observation/date thresholds are also reported in the audit.

Reported statistics include pooled and daily Spearman association, positive-day fraction, top-minus-bottom feature-quintile forward-return spread, mean feature values in top/bottom feature groups, mean feature values in forward winners/losers, winner-minus-loser feature difference, and sample counts.

## Cross-horizon replication gate (new)

Both existing pipelines now also emit `replication_candidates` in their winner-feature JSON output. This is the first controlled bridge from descriptive winner research toward future scoring research; it is deliberately not a live-score overlay.

A feature is listed only when, in the same direction, it satisfies all of the following in at least **3 required horizons**:
- at least 200 symbol/date observations and 20 qualifying cross-sectional dates per horizon;
- absolute mean daily Spearman rank association of at least 0.02;
- positive or inverse top-minus-bottom feature-quintile forward-return spread, matching the feature direction;
- direct mean feature difference between forward winners and losers matches that same direction;
- at least 55% directional consistency across daily rank associations and daily quintile spreads.

The output labels each result `replication_candidate_only`, records its direction and supporting horizons, and explicitly sets `live_score_affected=false` and `weight_change_approved=false`. A candidate is a priority for a new independent replication, not proof of prediction or profitability. The gate is intentionally conservative and may return an empty list when data is inadequate.

The gate does not solve multiple-comparison risk, market-regime dependence, current-constituent survivorship, overlapping-window dependence, or corporate-action uncertainty. These remain mandatory checks before any weight or signal-quality formula change. No automatic weight fitting, score override, candidate rank adjustment, entry decision, or probability claim is permitted.

## Feature families

The existing technical scorer components cover trend/moving averages, Ichimoku, Supertrend/SAR consensus, anchored VWAP, pullback quality, MACD, RSI, ROC, MFI and oscillators, squeeze context, volume expansion/relative volume, CMF, OBV, accumulation/distribution, and ADX/DI.

## Limitations

- No empirical result is available until the relevant workflow has a successful data artifact and the JSON/CSV outputs are inspected.
- Current constituents are evaluated over historical data; historical membership is not reconstructed. Survivorship bias remains.
- Corporate-action adjusted-price completeness and canceled/block-volume reconciliation are not fully certified.
- Overlapping forward windows and multiple feature/horizon comparisons can inflate apparent consistency. Replication on a fresh holdout is required.
- A feature association is not a win probability and cannot justify a production weight change by itself.
- Insufficient history, missing feature snapshots, small daily cross-sections, or missing holdout boundary must fail closed as insufficient evidence.
