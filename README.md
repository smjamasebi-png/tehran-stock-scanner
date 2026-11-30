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
- Separate fund-only outputs and walk-forward backtest artifacts, including composite-score bucket summaries (`reports/composite_score_walkforward_buckets.csv`).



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

For each instrument, the scanner now reports actual daily-record coverage over rolling
3-month, 6-month, 1-year, 3-year and 5-year windows. Each available window receives
an independent technical diagnostic score; unavailable windows remain null and show
their actual record count. The scanner also reports the oldest/latest available dates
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

## Reward-to-risk reporting

Each trade-plan scenario now exposes:
- Pullback entry range, stop, risk per share, 2R/3R targets and reward/risk ratios.
- Breakout confirmation trigger, retest band, stop, risk per share, 2R/3R targets and ratios.
- Legacy close-reference ratios for continuity.

Reward/risk is calculated from the scenario's defined entry (the midpoint of a pullback
range, or the breakout trigger) to its stop and target. It is a planning ratio before
slippage, fees, liquidity constraints, gaps and partial fills; it is not a probability
of success. A nominal 2R target does not mean a 2:1 expected return.
