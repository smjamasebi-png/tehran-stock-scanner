# Market closure versus transport failure — 2026-12-24

## Calendar context

Thursday 24 December 2026 (3 Dey 1405) is a normal weekly non-trading day for the Tehran market (the regular trading week is Saturday through Wednesday). Wednesday 23 December 2026 was also listed as a full-day closure for Imam Ali's Birthday. The market was therefore closed on the date of the latest diagnostics for calendar reasons.

This explains why there was no new intraday session/quote to obtain on 24 December. It does not explain DNS failures or TCP connection timeouts. A healthy data endpoint can still return the latest completed session snapshot on a non-trading day; the client must inspect the market date/timestamp and label the data as previous-session/closed-market, not live.

## Historical evidence: the transport problem predates today's closure

### 1 December 2026 — run 46725914984
The full MarketWatch request succeeded and returned 3,930 typed instruments (`market_watch_complete`). The fixed fund identity audit also passed. However, several `daily_history` requests to `cdn.tsetmc.com` failed with `ConnectTimeout` (roughly 46 seconds elapsed per request with the older retry policy), and the scanner later timed out. This proves that a TSETMC history route problem existed on a prior date, independent of the 24 December closure. It also shows that access can be endpoint-specific: MarketWatch was reachable while historical candles were not.

### 24 December 2026 — runs 51509314245 and 51515121132
The scanner could not obtain MarketWatch from either `cdn.tsetmc.com` or `cdn10.tsetmc.com`. The primary CDN returned connection timeouts; the mirror had DNS resolution failure. The run stopped before producing usable reports.

### 24 December 2026 — route diagnostics 51535917101
Both Ubuntu and Windows runners:
- received HTTP 200 from the GitHub API connectivity control;
- received HTTP 401 from MajidAPI and Tindex unauthenticated probes (TCP/TLS and HTTP reached the hosts; credentials are required);
- received HTTP 0 / connection timeouts for TSETMC CDN, WebGW, and new REST documentation routes;
- could not resolve the CDN mirror hostname.

An HTTP 401 is not a transport failure: it means the host was reached but the request was not authorized. HTTP 0 plus DNS/TCP failure is a network/transport problem. Market closure cannot produce this distinction or cause a DNS lookup to fail.

## Operational conclusion

- Do not interpret today's absence of live quotes as a scanner defect by itself; the exchange is closed.
- Do not interpret the TSETMC HTTP 0 / DNS errors as a market-closure response. They are separate connectivity failures and were observed on earlier trading dates too.
- On a closed day, if an endpoint is reachable, the scanner may use the last completed session only if its source timestamp/market date is explicit and the report labels it as previous-session data. Never label it as live.
- If the required source cannot be reached, keep the current fail-closed behavior and do not produce a misleading ranking or investor PDF.
- The diagnostic code now classifies `transport_unreachable`, `http_reachable_auth_required`, `http_reachable_access_denied`, successful HTTP responses and server errors separately.

## References
- Historical GitHub Actions run 46725914984 (2026-12-01): MarketWatch returned 3,930 instruments; subsequent daily history requests timed out.
- GitHub Actions runs 51509314245 and 51515121132 (2026-12-24): MarketWatch acquisition failed.
- Route diagnostics 51535917101 (2026-12-24): Windows and Ubuntu route evidence.
- OIC Exchanges report: Tehran Stock Exchange trading days Saturday–Wednesday.
- Current 2026 market calendar references list 23 December 2026 as Imam Ali's Birthday closure and Thursday–Friday as weekly closure.
