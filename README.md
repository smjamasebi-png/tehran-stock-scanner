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

