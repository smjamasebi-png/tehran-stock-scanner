# Options Strategy Scanner — design and safety contract

## Approved configuration
- Universe: option contracts on اهرم، دوایکس، نارنج، موج، توان.
- Reference capital: 300,000,000 toman (sizing ceiling, not a deployment target).
- Risk: defined-risk strategies only; analytically bounded worst-case loss required.
- Candidate threshold: estimated positive net-P&L probability >= 80%; a filter, never a guarantee.
- Monitoring target: every 15 minutes during Tehran regular session, Saturday-Wednesday, 09:00-12:30.
- Notifications: Telegram and ChatGPT where supported. Orders are never placed automatically.

## Data source and first milestone
Initial source: TSETMC CDN option chain endpoint:
https://cdn.tsetmc.com/api/Instrument/GetInstrumentOptionMarketWatch/0

The feed provides paired call/put rows with underlying code/price, strike, expiry, contract size, volume, turnover, open interest and bid/ask fields. This endpoint is unofficial/undocumented and may change; schema validation and fail-closed behavior are mandatory.

market_data.py treats last/close as unavailable unless the contract traded today, and only treats bid/ask as executable when displayed quantity is positive. Repeated prior prices and 1-rial placeholders are not live prices.

## Strategy scope
Eligible after exact payoff and execution checks: long call/put; call/put debit spreads; long straddle/strangle; debit butterfly/iron butterfly only with every leg and maximum loss verified. Credit vertical spreads stay disabled until collateral, exercise/assignment and order-fill risks are modeled. Covered positions require underlying capital sizing and explicit worst-case loss. Naked short calls/puts and uncovered short straddles/strangles are prohibited.

## Probability standard
Never label Black-Scholes risk-neutral probabilities as real-world win probabilities. Reports must separate risk-neutral valuation/Greeks from physical probability estimates. Physical estimates require historical underlying return scenarios and volatility regime. Out-of-sample walk-forward calibration must compare predicted-probability buckets with realized net win rates, sample count and confidence intervals. Until enough clean historical option snapshots and outcomes exist, probability is unvalidated and no >=80% actionable signal may be emitted.

## Execution and sizing
- Use executable bid/ask, not stale last or midpoint.
- Contract multiplier must be present and consistent; otherwise reject.
- Include fees, taxes where applicable, slippage and multi-leg legging risk.
- Respect displayed depth, volume, open interest, broker limits and available cash.
- Size below 300m toman and a configurable per-trade risk budget; never assume all capital is used.
- Require fresh, simultaneously executable quotes for all legs.
- Each report must show exact symbols, side, quantity, limit prices, debit/credit, max profit/loss, breakeven(s), payoff chart, exit/invalidating conditions and manual steps.

## Monitoring and notifications
GitHub Actions can schedule a 15-minute scan during session, subject to scheduler latency/missed runs. Scheduled workflows run only after merge to the default branch. Telegram requires Actions secrets for bot token and destination chat/channel ID; secrets must never enter source files/logs.

ChatGPT recurring automations do not support 15-minute cadence. Therefore same-frequency ChatGPT alerts cannot currently be promised. Telegram alerts plus saved reports can be automated; ChatGPT can analyze the latest report when asked. Do not claim either channel is live until configured and tested.

## Build stages
1. Feed/schema validation and target-underlying universe.
2. Pricing, IV, Greeks and exact multi-leg payoff.
3. Defined-risk strategy enumeration and order-book-aware leg matching.
4. Physical probability model and walk-forward calibration.
5. Fees, slippage, liquidity, risk budget and position sizing.
6. Persian reports, payoff charts, deduplicated alerts and auditable no-signal results.
7. Paper-trading shadow validation; no automatic orders.

## Current status
- TSETMC option-chain feed was live-probed in GitHub Actions; the last verified snapshot identified 159 target option pairs across four of the five named funds, with 360 bid/ask quote sides having displayed depth. This is a historical test snapshot, not a current market view.
- 11 tests passed on the previously verified commit. Additional stale-underlying and crossed-market safeguards have since been added and must pass CI before being treated as verified.
- Candidate enumeration is research-only. The report explicitly marks probability as unvalidated and disables actionable alerts.
- Underlying last price is used only when the feed reports underlying trading volume and trade count; otherwise the official close is used. Bid/ask snapshots are timestamped at retrieval and crossed/locked quotes are rejected.
- TSETMC connection failures use three bounded attempts with backoff. If the feed remains unavailable, the monitor writes an explicit feed_unavailable report and emits no candidate/signal rather than using cached prices.
- The Narang alias accepts both "نارنج" and "نارنج اهرم"; live contract availability still needs verification.
- No fees, taxes, slippage, exercise/settlement details, or broker execution constraints are yet included. Position sizing beyond a one-lot capital ceiling is disabled.
- The scheduled workflow is present in the feature branch only. It does not become an active 15-minute production monitor until reviewed and merged to the default branch. Telegram secrets and delivery are not configured.
- No probability-qualified live signal, automatic order, or profit guarantee is enabled.
