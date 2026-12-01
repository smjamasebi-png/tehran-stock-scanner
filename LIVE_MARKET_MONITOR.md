# Live Market Monitor

The full scanner produces a daily technical shortlist and a separate TSETMC Market Watch snapshot.
The live monitor polls the bulk Market Watch endpoint for that shortlist (default: 20 common stocks)
at a configurable interval (default: 60 seconds). It writes:

- `reports/live_market_snapshot.json`: latest quote and entry-zone state.
- `reports/live_market_events.jsonl`: timestamped polling history and recoverable errors.

Price fields are kept separate:
- `pDrCotVal` / `pl`: last traded price.
- `pcl` / `pc`: official closing price.
- `pf`: first/opening price.
- `py`: previous closing price.

Daily technical indicators and support/resistance remain based on validated daily history.
Live quotes only determine whether the current last trade is inside, above, or below the
pre-calculated entry zones. A quote with no confirmed trades today is not marked executable.
The monitor never places orders.

## Run

First run the full scanner and retain its `full-universe-scanner-diagnostic` artifact.
Then manually dispatch the **Live Market Monitor** workflow from this branch. Defaults are
20 candidates, a 60-second polling interval, and 300 minutes. Polling intervals below 15
seconds are rejected to avoid excessive requests. The monitor workflow is deliberately
manual: scheduled GitHub Actions jobs can be delayed or queued and should not be presented
as a guaranteed real-time feed.

The feed's upstream trade timestamp and market-open state are reported as unknown when
TSETMC does not supply them. A local receive timestamp is not proof of exchange freshness.
