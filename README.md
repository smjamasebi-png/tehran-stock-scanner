# Tehran Stock Scanner

Automated Tehran market screener using TSETMC market-watch and daily history data.

## Analysis coverage

The scanner evaluates and reports these research dimensions:

1. **Trend and indicators** — trend, momentum, MACD/RSI/ADX, Ichimoku, moving-average and participation evidence through the technical scoring engine.
2. **Elliott and classical structures** — heuristic wave candidates and classical chart formations from confirmed swing pivots.
3. **Price action** — market structure, candles, breakouts and retests.
4. **Divergences and Fibonacci** — regular/hidden RSI, MACD and MFI divergence; confirmed-swing retracement and extension zones.
5. **Market regime** — weekly/monthly trend, TSE index relative strength, equal-weight index relative strength and market/sector breadth.
6. **Volume and investor participation** — CMF/volume expansion, client-type buy/sell snapshot, and approximate daily OHLCV volume profile.
7. **Fundamentals** — unit-aware financial-statement comparison and Codal filing discovery/table extraction. A fundamental score is only used after comparable statements are normalized and verified.
8. **Risk and execution quality** — ATR, volatility, drawdown, trade-volume reconciliation, canceled/unknown trade disclosure and mechanical entry/stop/target references.
9. **Data integrity and corporate actions** — history quality, regular/block-trade separation, adjusted-price verification and explicit availability statuses.

## Composite score

Candidate lists are ranked by a provisional weighted composite score when available. Current research weights:

| Pillar | Weight |
|---|---:|
| Technical indicators | 40% |
| Price structure and patterns | 15% |
| Relative strength and market regime | 10% |
| Participation and investor flow | 10% |
| Verified fundamentals | 20% |
| Risk efficiency | 5% |

Unavailable pillars are excluded from the weighted mean and lower the reported evidence-coverage percentage; they are never silently converted to zero. The technical score and its family subscores remain visible separately. The composite weights are provisional and must be tested/recalibrated using out-of-sample walk-forward validation before they are treated as predictive.

## Important data limitations

- Elliott and classical pattern detection is heuristic, not a definitive wave count.
- Volume profile is an OHLCV typical-price approximation, not tick-level volume-at-price.
- Investor flow is a TSETMC client-type snapshot, not a historical cumulative flow series.
- Current regular-trade detail reconciliation separates valid, canceled and unknown-status rows; block instruments are not merged into regular volume.
- Block-trade reconciliation is not yet verified.
- A verified corporate-action adjusted-price feed is not yet connected. Returns around capital increases, splits and dividends can therefore be distorted.
- Codal filing discovery and Excel table extraction do not by themselves establish comparable financial statements. Missing/unverified fundamentals remain unavailable.
- Walk-forward results on a shortlist are subject to selection bias; costs, delisted symbols, survivorship and historical cancellation revisions must be addressed for robust research. The scheduled runner currently applies a configurable 100 bps (1%) round-trip stress assumption; this is not a verified fee schedule and must be sensitivity-tested against actual commissions, taxes and slippage.
- Scores and price levels are screening references, not automatic orders or guaranteed returns.

## Outputs

- `reports/top_20_stocks.csv`
- `reports/ready_for_entry_review_10.csv`
- `reports/watchlist_5.csv`
- `reports/top_candidates.csv`
- `reports/scan_summary.json`
- Separate fund-only outputs, plus `reports/stock_multi_horizon_diagnostics.csv` and `reports/fund_multi_horizon_diagnostics.csv` with flattened rolling horizons and regression-channel diagnostics.
- Walk-forward backtest artifacts, including staged exits, liquidity participation, cost sensitivity and pooled composite-score bucket summaries.



## Entry and exit price zones

Each symbol reports two conditional setups rather than a single buy price:

- **Pullback entry:** based on prior 20-session support and ATR(14). It is published
  only when support is within 2 ATR of the latest close; otherwise the scanner says
  to wait for a deeper pullback.
- **Breakout entry:** resistance plus an ATR buffer is the confirmation trigger.
  The retest band is shown separately; merely touching the trigger is not an entry.
- **Stops and exits:** each setup has its own invalidation level, 2R/3R targets,
  and ATR-based target zones for staged profit-taking.
- Candidate CSVs flatten the principal entry, stop and target-zone fields while
  retaining the full structured `trade_plan` in JSON reports.

These are conditional chart references, not orders or guaranteed fills. Confirm
latest regular-trade prices, cancellation reconciliation, liquidity, market regime
and corporate-action adjustment status before acting.


## Multi-horizon history and corporate-action diagnostics

For each instrument, the scanner reports actual daily-record coverage over rolling
1-week, 1-month, 3-month, 6-month, 1-year, 3-year, 5-year, 10-year, 15-year and
20-year windows. These are diagnostic return/trend/coverage views; the core
indicator score is not recalculated independently for every horizon. Unavailable
windows remain null and show their actual record count. The scanner also reports the oldest/latest available dates
and approximate calendar years available. It does not claim five years of coverage
when TSETMC returns less history.

The daily-history request asks TSETMC for all available records (Top=0). Technical
analysis therefore uses the available history, while the five named windows are
calculated separately for comparison. Minimum history-quality gates remain distinct
from the availability of each horizon.

### Corporate-action adjustment warning

The data adapter retains TSETMC's `priceYesterday` reference price and fetches
bulk `GetPriceAdjustByFlow` and `GetInstrumentShareChangeByFlow` event feeds for
Bourse and Farabourse. Price-adjustment records use the provider's
`pClosing / pClosingNotAdjusted` ratio; share-change records use
`numberOfShareOld / numberOfShareNew`. Duplicate share-change rows are removed,
and share events within seven days of a price-adjustment event are not applied
again. A `priceYesterday` discontinuity is used as a fallback for events not
covered by the bulk event feeds.

Raw OHLC values and applied factors are preserved in the output audit. These
TSETMC feeds are provider-reported but their historical completeness is not
certified, so the status remains **source-reported / unverified**. They do not
replace Codal notice validation or an independently verified total-return adjusted
price series. The inferred fallback must not be treated as verified for historical
return/backtest calculations.

## Staged-exit walk-forward experiment

Alongside the historical fixed-close baseline, the backtest now runs a separate
mechanical staged-exit experiment. It enters at the next session open, sets an
initial stop at 1.5 x ATR(14) measured on the signal date (with a conservative
2% price fallback only if ATR is unavailable), and allocates 40%/30%/30% of
position size to 2R/3R/4R targets. Any remainder exits at the end of the tested
5/10/20-session horizon.

Daily OHLC cannot reveal the true intraday path. If a bar touches both stop and
target, the simulation assumes the stop happened first. A gap through the stop
fills at the open; target fills are conservatively assumed at the target price.
This still does not model price-limit queues, order-book depth, partial real fills,
market impact or exchange execution priority. The staged result is therefore a
stress-test approximation, not an executable strategy or a claim of achievable
returns.

A separate normalized liquidity audit assumes a reference position equal to 1% of the preceding 20-session average daily volume and caps daily fills at 1% of that session's volume. Unfilled quantity receives zero credited P&L. This is a relative participation stress test, not a position size recommendation; it does not reconstruct order-book queues, price-limit priority or actual broker fills.

The runner exports `backtest_staged_exit_summary.csv` and
`backtest_cost_sensitivity.csv`. Composite-score results are also pooled into
`composite_score_pooled_calibration.csv` to reveal whether higher score buckets
actually show stronger forward returns. These pooled buckets remain shortlist-
biased, overlapping time-series observations; they are diagnostics only. The
weights and score thresholds are not automatically refit from this sample.

## Reward-to-risk reporting

Each trade-plan scenario now exposes:
- Pullback entry range, stop, risk per share, 2R/3R targets and reward/risk ratios.
- Breakout confirmation trigger, retest band, stop, risk per share, 2R/3R targets and ratios.
- Legacy close-reference ratios for continuity.

Reward/risk is calculated from the scenario's defined entry (the midpoint of a pullback
range, or the breakout trigger) to its stop and target. It is a planning ratio before
slippage, fees, liquidity constraints, gaps and partial fills; it is not a probability
of success. A nominal 2R target does not mean a 2:1 expected return.


## Non-blocking Codal enrichment and explicit market regime

Codal is an optional enrichment step and is **disabled by default** so an
unavailable Codal endpoint cannot delay or fail the market scan. Enable it
explicitly with the GitHub Actions variable/environment setting
`SCANNER_ENABLE_CODAL=true`. When enabled, the scan checks only a limited
technical shortlist, uses short connection/read timeouts, and stops after a
rate-limit or transport failure. Missing filings remain unavailable; they are
never imputed as zero or treated as negative fundamentals. The core technical
and market reports are generated independently.

The market context reports TSE and equal-weight index 20/60-session returns,
market and industry breadth, and a conservative bullish/mixed/bearish regime
label. The label requires both broad market participation and at least one
available benchmark direction; it is a screening filter, not a forecast.
Industry breadth is calculated from available regular-stock snapshots; no
unavailable sector index series is fabricated.

## Remaining data limitations and handling

- The legacy `old.tsetmc.com` history endpoint was unavailable during prior
  checks (`legacy_records=0`, timeout). No legacy-vs-current source comparison
  is claimed. The scanner uses the current TSETMC CDN history endpoint and
  preserves source/audit metadata.
- In the historical raw-data audit, 5,931 rows were inspected; 600 rows had
  zero-volume or invalid-price data, 601 had invalid intraday ranges, and 1,015
  had official closing prices outside the intraday high/low range. Of those,
  415 had non-zero volume and a last-traded price inside the intraday range.
  The implementation deliberately validates the last-traded price against the
  range but does **not** reject a row solely because official close is outside
  it, and never substitutes last price for official close.
- TSETMC adjustment-event feeds and reference-price fallbacks are retained as
  diagnostics, but remain source-reported/unverified. They do not prove complete
  historical adjustment coverage or total-return accuracy. Until an independently
  verified adjusted-price source is available, historical return/backtest results
  around corporate actions must be interpreted cautiously.
- Block/canceled-trade detail is kept as a lightweight audit warning/status; it
  is not allowed to become a long-running dependency of the daily scan.
- Historical universe membership, delisted-symbol survivorship, full point-in-time
  sector/index constituents, and a complete point-in-time cancellation history
  are not available from the current data sources. These cannot be honestly
  marked as resolved without additional historical data.


## Advanced confirmation signals (December 2026)

The technical engine adds a causal 60-session lowest-low anchored VWAP, OBV and
Accumulation/Distribution trend, relative volume, MFI, Bollinger Band width
percentile, Bollinger/Keltner squeeze context, ATR-normalized pullback quality,
and a prior-20-session failed/confirmed breakout flag. ADX/DMI, OBV, MFI and
CMF were already present and are now combined more explicitly in capped evidence
families to reduce double-counting.

The raw technical score remains distinct from `signal_quality_score`. A detected
failed upside breakout applies a conservative 12-point quality penalty without
rewriting the underlying technical score. Squeeze is context, not a directional
signal; a release requires subsequent price confirmation. The anchored VWAP is
an OHLCV approximation anchored to the lowest low in the trailing 60 sessions,
not a user-selected event anchor or tick-level VWAP. Absorption/order-book
interpretations are not inferred from daily OHLCV alone.

Signal quality is explicitly **not calibrated as a probability of profit**.
Any future probability label requires leakage-safe, out-of-sample, multi-symbol
walk-forward calibration and adequate sample size. The added features are
diagnostic until the new walk-forward comparison is completed.


## Automatic chart packs for selected candidates

Every market scan now generates separate chart packs for:
- The top 20 ranked common stocks.
- Up to 10 independently qualified ready-for-entry-review stocks (including names outside the top 20).
- The top 20 funds, in a separate fund-only directory.

Each PNG contains three panels: a short-term 60-session view with a 15-session scenario path, a medium-term 120-session view with a 30-session path, and a long-term 252-session view with a 60-session path. Each panel shows the actual closing-price history, a log-linear regression midline and ±1.5 residual-standard-deviation channel, a rolling 20-session high/low channel, and base/bull/bear mechanical paths. Stock charts also overlay the reference entry, stop, targets, and 20-session support/resistance when available.

Chart files and manifests are saved under `reports/charts/stocks/` and `reports/charts/funds/`. Each directory contains PNG charts plus `chart_manifest.json` and `chart_manifest.csv`; the run artifact uploads these with the other reports.

The base path extrapolates the fitted historical trend. Bull/bear paths apply a symmetric square-root-of-time volatility envelope. They are illustrative scenarios, not calibrated probabilities, certainty bands, or price targets. Regression channels are statistical envelopes and are deliberately distinguished from the separate rolling swing channel. Insufficient history or chart errors are reported in the manifest instead of silently fabricating a chart.

## Scheduled full-market scans

The GitHub Actions workflow `.github/workflows/full-universe-scanner-diagnostic.yml` is installed on the default branch so GitHub can trigger scheduled runs.

- Tehran local time: 09:15, 10:15, 11:15 and 12:15.
- Days: Saturday through Wednesday.
- UTC cron: `45 5,6,7,8 * * 6,0-3` (Tehran is UTC+03:30; no seasonal clock change is assumed).
- Manual execution remains available through **Actions → Full Universe Scanner Diagnostic → Run workflow**.
- Manual runs expose an optional `scanner_ref` input, so a tested branch or tag can be selected without editing the workflow.
- Scheduled runs use `feature/investor-ready-multihorizon-report` as the scanner source. The workflow definition itself stays on the default branch, as required by GitHub scheduled workflows.
- The scanner source is deliberately separated from the workflow's default-branch revision. Promote application code to `main` only after review and a successful full test/scan; do not merge a diverged development branch wholesale.

### Extending the schedule safely

To add or change scan times, edit the UTC cron entries under `on.schedule` in the workflow on the default branch. Keep `workflow_dispatch` so immediate manual runs remain possible. Add a matching Tehran-time comment for every cron expression, and verify the UTC conversion before committing. Multiple cron entries may be added; avoid overlapping runs and review Actions usage before increasing frequency.

The workflow keeps the 30-minute scanner cap, one worker, bounded numerical-library threads, RAM telemetry, test/compile checks, and 14-day report artifact retention. These are operational guardrails, not guarantees that GitHub-hosted runner capacity or free usage will always be available.
