# Winner technical-feature research

This report is deliberately diagnostic-only. It records how normalized technical
component grades observed at signal close relate to next-session-open forward
returns in the chronological holdout period. For each horizon and signal date,
the top and bottom feature quintiles are compared cross-sectionally.

The research is constrained to the same instrument shortlist used by the
existing backtest. It therefore does not remove selection or survivorship bias.
Corporate-action adjustments and historical cancellation/block-volume data also
remain incompletely certified.

No live score, score weight, candidate ranking, entry gate, or probability
estimate is changed by this experiment. A feature can be considered for a
future score change only after adequate independent samples, positive
cross-sectional association across multiple horizons, stability across market
regimes, and a fresh untouched holdout review.

For each signal date and horizon, the report also identifies the forward-return
top and bottom quintiles and compares the technical feature values they had at
signal close. This direct winner-versus-loser profile is reported alongside
feature-ranked return spreads, so the report answers both directions of the
question: whether high feature readings preceded better returns, and whether
future winners already exhibited higher/lower readings.

A cross-section is included only when at least 10 distinct symbols are present
for that signal date and horizon. This avoids treating very small daily
shortlists as meaningful winner/loser comparisons. The threshold is configurable
for tests and controlled research, but the default production report uses 10.


Before calculating cross-sectional ranks, repeated signal rows are collapsed to
one observation per symbol, signal date, and horizon. When a symbol has multiple
confirmed patterns on the same date for the same horizon, its net forward return
and point-in-time feature snapshots are averaged. This prevents a symbol with
many detected patterns from being counted as several independent names. The
audit reports raw holdout rows, resulting symbol-date-horizon observations, and
the number of collapsed duplicate rows.

The upper quintile uses a strict percentile-rank boundary (> 0.80), while
the lower quintile uses <= 0.20. This avoids including the 80th-percentile
observation in both the middle 60% and the upper group, which would otherwise
make a 10-symbol cross-section contribute three names to the nominal top
quintile.


Before calculating cross-sectional ranks, repeated signal rows are collapsed to
one observation per symbol, signal date, and horizon. When a symbol has multiple
confirmed patterns on the same date for the same horizon, its net forward return
and point-in-time feature snapshots are averaged. This prevents a symbol with
many detected patterns from being counted as several independent names. The
audit reports raw holdout rows, resulting symbol-date-horizon observations, and
the number of collapsed duplicate rows.

The upper quintile uses a strict percentile-rank boundary (> 0.80), while
the lower quintile uses <= 0.20. This avoids including the 80th-percentile
observation in the nominal top quintile.

## Full-current-universe validation

The independent technical-universe validation also exports point-in-time
technical component snapshots for each score-ready signal and runs this
winner/loser analysis on its chronological holdout. This expands the research
input beyond the top-candidate shortlist to all regular common stocks present
in the latest MarketWatch universe snapshot, subject to sufficient daily
cross-sections and score readiness.

This is still not a point-in-time historical universe: current constituents
are tested over historical data, so survivorship bias remains. Rows with
insufficient indicator coverage to produce a ready technical score are not
included in this first full-universe extension. The report states this exact
universe description and preserves the holdout boundary. It remains
descriptive-only and does not change live scoring weights or entry decisions.
