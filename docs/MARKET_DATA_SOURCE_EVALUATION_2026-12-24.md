# Market data source evaluation — 2026-12-24

## Decision summary

No alternate provider is approved for production. The scanner must fail closed rather than label stale, partial, or unaudited data as live.

## Repeated runner diagnostics

GitHub-hosted Ubuntu and Windows runners were able to reach `api.github.com`, but could not establish HTTP connections to:
- TSETMC CDN MarketWatch (`cdn.tsetmc.com`)
- TSETMC mirror (`cdn10.tsetmc.com`)
- TSETMC legacy host (`old.tsetmc.com`)
- Official gateway (`webgw.tse.ir`)
- New official REST documentation host (`api.tsetmc.com`)

The official gateway's market date, cash market-watch, and ETF market-watch probes timed out on both operating systems. This is a destination-specific connectivity failure from these runner environments; the tests do not establish its underlying cause.

## Rejected / pending candidates

### MajidAPI
The two advertised public endpoints (`action=stocks` and `action=lastTradingDay`) returned HTTP 401 on both Ubuntu and Windows diagnostics. No authenticated free access, data contract, coverage, or history was verified. Not integrated.

### Tindex
Official developer documentation says:
- A free developer account and user-owned bearer token are required; anonymous calls return HTTP 401.
- Free quota is 3 requests/minute and 300 requests/day.
- The documented compact indicator history is capped at 100 days.
- The docs refer to a paginated stock screener and stock candle endpoints, but the accessible reference does not establish a bulk OHLCV history feed sufficient for a 700+ regular-stock scanner under the free quota.
- The user must create and protect their own token; the repository must never contain a token in source.

A no-credential Tindex API route probe is added only to confirm runner connectivity. HTTP 401 is expected without a token and is not considered data-source success. Even with a token, do not integrate Tindex until its actual stock screener/candle endpoints, OHLCV semantics, date coverage, request cost per full scan, licensing/attribution, symbol identity mapping, and several-session freshness have been verified. A 300/day cap is likely insufficient if one request per instrument is needed.

## Production acceptance checklist

Any proposed replacement must pass all of these before a production adapter is enabled:
1. Written/clear permission and no-cost terms for the intended use.
2. All ordinary shares across بورس، فرابورس، بازار پایه, with stable unique instrument identifiers and reconciliation against the scanner universe.
3. Full daily OHLCV history sufficient for the required indicators and 120-session validation horizon; documented price units and corporate-action semantics.
4. Timestamp/freshness checks across at least three separate market sessions, including intraday/live semantics if claimed.
5. No hidden per-symbol request count, rate-limit, or quota issue; the complete 700+ symbol scan must fit within 30 minutes and the provider's free allowance.
6. Cross-source spot checks for representative liquid/illiquid symbols, halted instruments, rights, funds, market-base instruments, and edge cases.
7. Deterministic tests for malformed, stale, duplicated, missing, and partial payloads; fail-closed behavior on any failed gate.

## Current safe behavior

- No BrsApi integration, proxy, paid API, or unverified fallback.
- No cached quotes represented as current prices.
- The core scan and all dependent reports remain unavailable when required live MarketWatch data cannot be acquired.
- The existing two daily workflow schedules and manual trigger remain unchanged.
