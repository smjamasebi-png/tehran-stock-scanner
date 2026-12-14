# Tehran Stock Scanner — verified continuity checkpoint
Date: 2026-12-14 (UTC)
Repository: https://github.com/smjamasebi-png/tehran-stock-scanner
Default branch: `main`
Verified main HEAD: `9df2b62ace3a7446030446c3847a0bb1bf611b69`

## Latest production scan
- Workflow: Tehran Stock Scanner #167
- Run: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/49271738901
- Conclusion: success; both `scan` and `universe-validation` jobs succeeded.
- Scanner runtime: 1,077 seconds (17m57s), below the 30-minute scanner-step timeout.
- Candidate output: 20 candidates.
- Universe snapshot: 650 exact instrument codes = 360 regular common-stock rows + 290 special-market variants (8 odd-lot, 282 compensation-market, 0 block-trade); 0 unresolved variants.
- This is not evidence of 650 distinct companies or complete coverage of the expected ~700 listed companies. Prior MarketWatch market-filter requests returned identical payloads; coverage remains inconclusive.
- The configured user TAL override `کاذر3` is retained in code, but it was not present in the current live MarketWatch rows; current run therefore reports 0 confirmed TAL rows. Do not infer the override failed without checking whether the instrument was present in the source payload.
- Full-universe history validation processed 360 regular rows; 351 completed with 284,823 trade observations. The remaining 9 must not be silently treated as validated.
- The chronological test partition again failed directional score governance. For 5/10/20 sessions, mean daily cross-sectional Spearman was -0.0209/-0.0512/-0.0666; positive-day fraction 43.48%/31.52%/25.00%; top-minus-bottom score spread -0.3661%/-0.9056%/-1.6208%.
- Keep `entry_review_enabled=false`; do not fit weights or reverse score direction against this outer test.

## Independent outputs for scan #167
- Walk-forward backtest workflow #6: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/49275085467 — success.
- Backtest processed 165/165 instruments, 231,258 trades, 13,158 summary rows, zero data errors; duration 1,925 seconds. Its separate score-governance gate remains `not_approved` and entry review remains disabled.
- Optional investor report workflow #7: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/49275090271 — success.
- Investor report processed 20 candidates, recovered 20/20 daily histories with zero history errors, and generated a 9,783,340-byte Persian PDF.
- Latest PDF release asset: https://github.com/smjamasebi-png/tehran-stock-scanner/releases/download/latest-report/investor_mobile_report.pdf

## Workflow and user constraints verified
- Main scanner workflow retains manual `workflow_dispatch` and two daily scheduled triggers on Tehran trading days (11:00 and 12:45 Tehran).
- Core scan and independent report/backtest workflows are decoupled. Optional report/backtest failures cannot invalidate the completed core scan.
- Scanner step timeout remains 30 minutes; enclosing job timeout is 40 minutes.
- No changes were made to scoring direction, weights, ranking, or entry governance.
- Do not merge experimental PRs without explicit user approval.
- Keep project costs at zero; do not introduce paid services.
- Preserve the agreed fund scope (equity, leveraged, saffron only) and exclusions; do not spend disproportionate time on block/cancellation research.

## Open research PR
- PR #101, `feature/nested-training-validation`: https://github.com/smjamasebi-png/tehran-stock-scanner/pull/101
- Head: `0c3b9342e19f9d47dcb57894256e3119141fe4dd`
- Regression run #320: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/49030875972 — success.
- Change adds an inner chronological fit/validation split strictly inside outer training, with an exit-date embargo; outer test remains untouched. It does not change score weights or entry governance.
- PR remains open and unmerged. Review further; do not merge without user approval.

## Next actions (priority order)
1. Reconcile complete market coverage independently: establish whether MarketWatch honors `market` filters, compare exact instrument codes with authoritative exchange/market listings or another TSETMC endpoint, and distinguish companies from special instrument variants. Do not claim full coverage or expand production universe from identical responses alone.
2. Review the nested training-only validation PR and evaluate score families only on `train_fit` / `train_validation`; preserve the existing outer test untouched. Any later model selection requires a new future holdout.
3. Audit the live fund shortlist against the user's approved equity/leveraged/saffron scope and exact TSETMC IDs, including the explicit exclusions.
4. Keep entry review disabled until score governance passes on an untouched holdout and point-in-time universe validation is adequate.
5. Preserve manual execution, twice-daily schedule, no-overlap concurrency, 30-minute scan timeout, and optional output isolation.
