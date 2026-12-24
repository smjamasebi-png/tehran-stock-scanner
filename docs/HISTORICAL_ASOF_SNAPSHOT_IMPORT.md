# Historical as-of snapshot import

This offline utility reconstructs a **technical-score snapshot** for a specified
historical session from a user-supplied CSV. It does not call TSETMC, mutate
the live scanner, create forward returns, or produce a buy recommendation.

## Input format

One row per instrument/session, with these columns:

`ins_code,symbol,date,open,high,low,close,volume`

- `date` must be a Gregorian `YYYYMMDD` session date.
- `ins_code` is the TSETMC numeric instrument identifier.
- Prices must all use the same unit; the normal TSETMC convention is rial.
- If supplied, `yVal` must equal 300 (ordinary common shares); other yVal rows
  are rejected. Without yVal, the input universe is explicitly uncertified.
- Include at least 120 valid sessions through and including the target date.
- Do not pre-filter out delisted/inactive names if a point-in-time universe is
  intended. The tool can only rank the instruments actually present in input.

## Run

For Monday 30 Azar 1405 / 21 Dec 2026:

```bash
python scripts/reconstruct_historical_snapshot.py \
  --input /path/to/ohlcv_history.csv \
  --as-of 20261221 \
  --output-dir reports/historical_20261221
```

The script excludes rows after the target date before calculating indicators,
requires an exact target-session bar for each symbol, rejects duplicate
instrument/date rows and invalid OHLC ranges, and uses the existing
`calculate_indicators` plus `score_latest_signal` implementation.

## Outputs

- `historical_technical_ranking.csv`: technical-score ranking; only symbols
  that pass the existing score data-coverage gates receive a rank.
- `historical_snapshot_audit.json`: row counts, future-row exclusions,
  rejected instruments, yVal scope and limitations.

The signal-quality field remains heuristic and explicitly
`uncalibrated_not_probability`. This utility does **not** create a full
investor report, live quote audit, liquidity/volume audit, trade plan, or
forward-return/winner-feature evidence. Corporate-action adjustments and
block/canceled-volume reconciliation must be validated separately.

A result is only as reliable as its input file. Before using it, independently
verify the data provider's permission/licence, date coverage, instrument IDs,
market coverage, OHLCV semantics, price unit and missing/duplicate sessions.
