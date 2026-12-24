# Tehran Stock Scanner — Operations and Handoff

_Last verified: 2026-12-24. This file supersedes the older PR #51 / integration-branch handoff text._

## Source of truth and current repository state

- Repository: `smjamasebi-png/tehran-stock-scanner`.
- Default branch: `main`.
- Latest main commit at this checkpoint: `4679628da50fa03240c9a765b89175d24589d2ae` (historical snapshot importer and legacy route diagnostics).
- Relevant merged work:
  - PR #148 — Tindex no-credential connectivity probe and source acceptance gates; merge `7c56725e181726d4c4fab8d5625534204286176d`.
  - PR #150 — distinguish transport failure from HTTP/auth responses; merge `0a711c3e7a5d7bc2fda020ed96503e840d414862`.
  - PR #151 — market-closure/transport checkpoint; merge `2620de97ee56a19c855901ce2cbc2785b769af4e`.
  - PR #152 — refresh operational handoff and clarify winner research; merge `aa673372700ad7a3c7535ac0df0b3ba2076a8398`.
  - PR #153 — full-universe validation expanded to 5/10/20/60/120 sessions; merge `3407de33e333fb66e0c47c7936e9ba7a55d0624c`.
  - PR #154 — additional provider rejections documented; merge `7d8860b7175c386d8ba6382ee1ce46fcbceecd8f`.
  - PR #155 — shortlist backtest expanded to the same five horizons; merge `34264c6848805aa421e43335dc9cdde1b1f75dd2`.
  - PR #157 — optional backtest default lookback raised to 500 sessions; merge `b8ccfbce348b8a6547d034f27f70ce178191e470`.
  - PR #159 — latest investor PDF stale-report guards and source-run freshness checks; merge `909e772ddfd2f3b2818bd254dbd750806a480954`.
  - PR #160 — integration test proves backtest stops after repeated TSETMC transport failures; merge `9e9680eaf775408e56bbbcdfc7e326265f6fd97d`.
  - PR #161 — fixes GH_REPO context for the freshness workflow; merge `c71a279a5e0345b3873e154d50518d1198122d35`.
  - PR #163 — requires complete 5/10/20/60/120-session evidence before winner research is labelled complete; merge `6db7c4f7712e5ec2de91439ecfc19c3251beff19`.
  - PR #164 — documents the five-horizon evidence gate and Tindex free-tier limits; merge `2fb142e8b084f1f0e32bab19a1d1344d8e1df085`.
  - PR #165 — schedules read-only route diagnostics before, during and after Tehran trading sessions; merge `be184934b283ece697795264197959acfdf82de2`.
  - PR #166 — records the final scheduled-diagnostics verification, 390-test result and current market-data blocker; merge `e76eb590539477adbe53a840e17093413ec34994`.
  - PR #167 — refreshes the final operations handoff with the verified main SHA and report freshness status; merge `1aade4515b358d93574dffd6fa72a732b97c0ba3`.
  - PR #168 — records the final open-items audit and remaining data blockers; merge `633cdbd1b22e2349e4c1cbdacbe4958aa5913736`.
  - PR #169 — adds the leakage-safe offline historical technical snapshot importer; merge `350cd104dee9d72dab46e7d57981db208c682a25`.
  - PR #170 — adds diagnostic-only legacy TSEv2 HTTP and members-chart history probes; merge `4679628da50fa03240c9a765b89175d24589d2ae`.
- Latest PR regression suite for the five-horizon completeness guard: run `51553047494`, **389 passed**. Main post-merge verification run `51553250275` completed successfully: **389 passed** on commit `6db7c4f7712e5ec2de91439ecfc19c3251beff19`. The report-freshness safeguards passed in PR #159 run `51549401171`; the backtest circuit-breaker integration test passed in PR #160 run `51549816391`.
- Latest open PR observed: #54, leveraged ETF options foundation. It belongs to the separate Apall/options workstream. Do not mix it with or change it as part of the Tehran stock scanner.
- Never claim a current live ranking, PDF, or full scan unless the corresponding workflow run and artifact have been inspected.

## Project priorities

1. Reliable, no-cost, permitted market data.
2. Technical score validation and winner/loser research, without unvalidated score-weight changes.
3. Auditable coverage of ordinary shares in بورس، فرابورس and بازار پایه, plus only the requested fund groups.
4. Complete Persian investor report, only from a successful scan artifact.
5. Repeatable operations, regression tests, archives, and honest status reporting.

## Current live-data diagnosis

- Run `51515121132` (24 Dec) failed at MarketWatch acquisition; no valid scanner report/PDF was produced.
- Earlier run `51509314245` failed similarly.
- Historical run `46725914984` (1 Dec) received a MarketWatch payload of 3,930 instruments, but subsequent daily-history requests timed out. The failure predates the 24 Dec market closure and was endpoint-specific at that time.
- Latest dual-OS route diagnostics: run `51545057030`, both Ubuntu and Windows jobs completed. GitHub API returned HTTP 200; unauthenticated Tindex and MajidAPI probes returned HTTP 401 (hosts reachable, credentials required); TSETMC CDN, CDN mirror, WebGW and REST docs routes returned HTTP 0 / transport-unreachable, including CDN mirror DNS failure. Official WebGW market-date/cash/ETF requests timed out.
- A green route-diagnostics workflow means the probes completed and artifacts uploaded; it does not mean market-data sources were reachable.
- Market closure explains absence of a current-session quote, not DNS/TCP failure. If a data endpoint is reachable on a closed day, use only a timestamped previous-session snapshot and label it accordingly.
- No production fallback has been approved. Do not add a paid API, proxy, BrsApi, unauthorised source, or stale cached quote presented as live.

## Provider evaluation

- TSETMC official routes are currently unreachable from both hosted runner operating systems in the latest diagnostics.
- MajidAPI advertised endpoints returned HTTP 401 without authorization; free access, terms, complete coverage, and historical OHLCV have not been verified.
- Quantio's published free tier advertises 100 calls/day and only 30 days of OHLCV history; it does not meet the documented 120-session research/full-universe needs without an unverified bulk allowance.
- Fundai's developer routes are credit-metered and therefore conflict with the no-budget constraint.
- Community TSETMC clients/gateways are wrappers around the same underlying source, not independent data; no proxy or paid hosting is authorized.
- Tindex is reachable at the host level but returns HTTP 401 without a user-owned token. Published free-tier limits previously reviewed: 3 requests/minute and 300 requests/day; accessible documentation does not establish a complete 700+ instrument OHLCV feed within quota. A token alone is not approval for production integration.
- Rechecked Tindex's current official developer reference on 24 Dec 2026 (`https://tindex.app/developers/`): anonymous requests are explicitly rejected; the free developer tier requires a personal bearer token, permits 3 requests/minute and 300/day, and the published history/candles endpoints cap historical data at 100 days. The page identifies 1,644 active Tehran Stock Exchange tickers in one stock category, but does not document full بورس+فرابورس+پایه coverage or 500-session OHLCV. Therefore Tindex is not a suitable primary scanner/backtest source under the current no-budget/500-session requirements. No token was created or stored, and no integration was made.
- Do not ask the user to paste secrets into chat. If a provider passes documentation and quota review, use a GitHub Actions secret and a diagnostic-only adapter first.
- Production acceptance gates: clear no-cost terms and permission; exact stable instrument identity; all required market groups; adequate daily OHLCV history; documented price units/corporate-action semantics; source timestamps and freshness across at least three sessions; request volume within free quota and 30-minute scan cap; cross-check liquid/illiquid, halted, rights, funds and market-base instruments; fail-closed tests for stale, missing, duplicated and malformed payloads.

## Market universe and funds

- Raw MarketWatch coverage is reported by `flow` and `yVal`, with missing/duplicate `ins_code` counts. Its status is intentionally `observed_not_completeness_certified`; a raw row count is not proof of complete exchange coverage.
- Ordinary common stocks are separated using `yVal=300`; rights, funds and other instrument types are not silently mixed into the ordinary-stock list. Market-base classification uses verified metadata such as `flow`; suffix-3 alone is not sufficient.
- Fixed fund identity matching requires exact `ins_code` and normalized symbol. Only the user's requested equity, leveraged and saffron fund groups are included; lookalikes and unverified IDs fail closed.
- Do not widen the universe based on a target count alone. Reconcile exact instrument IDs and market metadata.

## Technical scoring and winner research

- Live technical score and signal-quality score remain heuristic diagnostics, not calibrated probabilities of profit.
- Missing indicator components are not treated as negative evidence. Entry eligibility must remain blocked unless quote, volume audit, and entry confirmation gates pass.
- Two winner-research outputs are distinct:
  1. `run_backtest.py` creates `winner_technical_feature_research.json` and `winner_technical_feature_associations.csv` from the shortlist backtest.
  2. `run_universe_validation.py` evaluates all regular common stocks in the latest MarketWatch snapshot and creates `technical_universe_winner_feature_research.json` and `.csv`, restricted to score-ready observations in the chronological holdout.
- Both pipelines now evaluate 5, 10, 20, 60 and 120 sessions (approximately 1 week, 1–2 weeks, 1 month, 3 months and 6 months). The shared backtest horizon constant also drives the shortlist report metadata.
- PR #163 now passes the required horizon list explicitly to both winner-research pipelines. The report status is `completed_descriptive_only` only when every required horizon has at least one feature/horizon pair meeting the sample thresholds; missing horizons and observed-but-insufficient horizons are separately listed. Partial evidence is labelled `partial_horizon_evidence`, never complete.
- Both are descriptive-only: one averaged observation per symbol/date/horizon, minimum 10 distinct symbols per date, top/bottom quintile comparisons, Spearman associations and sample audits. They do not change production score weights or buy rules.
- Full-universe governance requires all five holdout horizons and fails closed if any are missing or fail.
- The full-current-universe analysis is not a historical point-in-time universe. Survivorship bias remains; corporate-action and canceled/block-volume completeness remain limitations.
- No fresh empirical winner-feature report has been generated because the latest full scanner run failed before producing the artifact required by the independent validation job.

## Reports and workflows

- Main workflow: `.github/workflows/main.yml`.
- Manual `workflow_dispatch` remains enabled.
- Schedules on Tehran trading days (Saturday–Wednesday):
  - Route diagnostics: 05:15 UTC = 08:45 Tehran (pre-open), 07:30 UTC = 11:00 (intraday), 10:45 UTC = 14:15 (after close); runs on both Ubuntu and Windows and remains manually dispatchable.
  - 07:30 UTC = 11:00 Tehran intraday scan.
  - 10:00 UTC = 13:30 Tehran after-close scan.
- From 8 Dey 1405 (29 Dec 2026), continuous trading in specified Tehran Exchange markets changes to 09:00–13:00; closing auction in first/second stock markets is 13:15–13:30. The 13:30 Tehran scan is intended to run after this close; this timing must be checked against any later exchange notice and must not be generalized to every Farabourse instrument.
- Scanner step cap: 30 minutes. Main scan job cap: 40 minutes. Independent full-universe validation job cap: 45 minutes and runs only after a successful core scan (for scheduled runs, after-close schedule only).
- A successful core scan uploads `tehran-stock-screener-reports`, publishes core archive, and queues independent backtest and investor-report workflows. Investor PDF generation is separate and must use the exact source run artifact.
- Full-universe validation outputs include `technical_universe_validation.json`, summary/buckets/instrument audit, market-filter audit, and full-universe winner-feature JSON/CSV. It is not expected to run when the core scan fails.
- The independent walk-forward backtest and investor-report workflows can also be manually dispatched with a completed source run ID.
- Never run repeated full scans while the source remains unreachable; they will waste runner quota without improving evidence.

## Report freshness automation

- PR #159/#161 add release-note freshness controls: a failed core scan marks `latest-report` as stale; a push-to-main metadata-only workflow rechecks the latest scanner run; investor-report publication verifies the source run succeeded and is still the newest main scan; successful publication writes source/run timestamps; a failed report publication marks the release stale.
- The first post-merge freshness execution exposed missing GitHub repository context and did not update the release. PR #161 added `GH_REPO`. The corrected run `51550224867` completed successfully and the GitHub release API now confirms the `latest-report` body begins `STALE / NOT CURRENT`, referencing failed scanner run `51515121132`.
- The PDF binary remains the 16 Dec artifact; the release note now explicitly warns users not to use it as current market guidance. It will only be replaced after a newer successful scan and successful report generation.

## Last successful report — explicitly historical, not current

- Last successful core scanner run: `49753192453` on 2026-12-16 08:26 UTC, source commit `01369d78b12e5076673396f3abef49cfd307acb3`.
- Its independent Persian investor-report job: `49755157717`, completed successfully using source run `49753192453`.
- The PDF was generated with 20 candidate cards, 20/20 histories recovered, 20/20 charts validated, PersianSans font and RTL shaping. PDF size: 9,842,812 bytes.
- Verified release asset: [latest available investor PDF](https://github.com/smjamasebi-png/tehran-stock-scanner/releases/download/latest-report/investor_mobile_report.pdf). The asset was last updated 2026-12-16 08:38 UTC. As of this checkpoint (2026-12-24), it is eight days old and must **not** be presented as a current market recommendation or used to place an order.
- The report itself correctly states `entry_review_enabled=false`; its heuristic score/quality labels are not calibrated probabilities and no buy-now permission is granted. It also warns that entry levels were calculated from the prior full daily candle and that the live quote was timestamped 2026-12-16.
- Full-universe validation was skipped on core run `49753192453` because it was not the after-close schedule. Therefore the five-horizon full-universe winner research still has no empirical output.
- Latest backtest attempt on that source artifact: run `49755154264` failed at the 65-minute step timeout after repeated daily-history connection timeouts. Earlier run `49525710265` on 15 Dec succeeded. The current bounded circuit-breaker code was added later and has passed deterministic tests, but has not yet been live-validated against the present outage.
- Subsequent core scans on 16–24 Dec failed at MarketWatch acquisition. The 16 Dec PDF remains the last available report, not a current report.

## Verified runs

| Run | Purpose | Result |
|---|---|---|
| `51545056994` | Main regression tests on code-equivalent revision | 379 passed |
| `51545057030` | Route diagnostics, Ubuntu + Windows | probes completed; TSETMC unreachable |
| `51545121062` | PR #151 documentation regression | success |
| `51515121132` | Full scanner | failed at MarketWatch; no usable reports |
| `51509314245` | Full scanner | failed at MarketWatch |
| `46725914984` | Historical full scanner attempt | MarketWatch 3,930 rows; daily-history timeout |

## Remaining work — ordered, with blockers

1. **Data source (blocking):** find a permitted free source or legitimate accessible TSETMC environment. Validate terms, identity, coverage, history, freshness and quota before production.
2. **Next market-session verification:** run the scheduled pre/intraday and after-close diagnostics; inspect source timestamp, row count, unique IDs, market flow/yVal distribution, quote semantics and history. Repeat across at least three sessions.
3. **Full-universe winner research:** after a successful core scan, inspect the independent validation artifact and both winner-feature reports. Report feature/horizon sample counts and uncertainty; do not infer probability or alter weights from descriptive associations alone.
4. **Coverage certification:** compare raw `yVal=300` IDs with regular and special-market output by exact `ins_code`; quantify missing, duplicate and unclassified instruments by market. Keep the claim uncertified until reconciled with an authoritative exchange universe.
5. **Investor PDF:** generate only from a successful current scanner artifact; verify RTL Persian text, all charts, cards, horizons, entry/stop/targets, risk/reward and data timestamps.
6. **Trade/volume limitations:** continue separate review of regular vs block trades, canceled/unknown statuses, and daily volume reconciliation. Do not infer cancellations from residual differences.
7. **Corporate actions and history:** document verification level of adjusted prices and preserve uncertainty; do not claim certified total-return history without evidence.
8. **Operational cleanup:** retain the 30-minute scanner cap, 40-minute job cap, two schedules, manual trigger, fail-closed behavior and independent workflows. Inspect releases/artifacts after every successful scan.

## Continuity rules

- Read this file, `PROJECT_STATUS.md`, and the latest dated checkpoint before continuing.
- Recheck main SHA, open PRs and relevant Actions runs directly in GitHub.
- Preserve the Tehran scanner as priority #1 and keep the Apall/options PR separate.
- Never report a test, scan, artifact, PDF, or market-data result without inspecting its actual run/output.
- No unapproved paid source, proxy, BrsApi, or secrets in chat/source.
- At each milestone, update the dated checkpoint with exact SHA, run IDs, outcomes and remaining blockers.


## Open-items audit — 2026-12-24 (latest)

- Main branch: `1aade4515b358d93574dffd6fa72a732b97c0ba3`.
- Repository audit: no open scanner pull requests and no open GitHub issues. The only open PR is #54 (`feature/options-strategy-scanner`), belonging to the separate Apall/options project; do not merge or modify it as part of the Tehran scanner.
- Latest deterministic main regression suite: 390 passed (`51554704030`); the documentation-only handoff PR regression also passed 390 tests (`51555662190`).
- Investor-report freshness workflow `51555858592` completed successfully and continues to mark the existing PDF `STALE / NOT CURRENT`. The binary remains dated 16 Dec 2026.
- No current full scanner result exists. The last full scan `51515121132` failed at MarketWatch acquisition. Do not retry repeatedly until a permitted market-data route is reachable.
- Next Tehran market session after Thu 24 Dec 2026 is Sat 26 Dec 2026 (5 Dey 1405). The scheduled diagnostics should be reviewed at 08:45, 11:00 and 14:15 Tehran time; the core scan remains scheduled at 11:00 and 13:30. This calendar statement is based on the weekly Saturday–Wednesday schedule; verify any exchange-specific holiday notice before interpreting a missing run as a failure.
- Remaining blocking work is external-data dependent: validate a free/permitted source or legitimate TSETMC access; then perform at least three-session freshness/coverage/identity checks; only then run full-universe five-horizon winner research, certify market coverage and generate a new investor PDF.
- No score weights, entry rules, provider credentials, paid service, proxy or BrsApi were changed.


## Historical snapshot import — 2026-12-24

- PR #169 adds `scripts/reconstruct_historical_snapshot.py`, an offline point-in-time technical snapshot importer for a supplied normalized OHLCV CSV.
- It filters out every row after the requested date before calculating indicators; requires an exact target-session bar, at least 120 sessions by default, unique instrument/session rows, valid OHLC ranges and numeric OHLCV; when yVal is present it requires yVal=300 on every supplied row for the instrument.
- Reuses production `calculate_indicators`, `add_volume_average` and `score_latest_signal`; does not alter live scan, score weights, entry rules, provider access or the Apall/options project.
- Outputs `historical_technical_ranking.csv` and `historical_snapshot_audit.json`. This is a technical-score snapshot only, not a forward-return backtest, buy signal or investor PDF.
- PR #169 regression run `51620156384`: **395 passed**. Initial test run `51619706237` exposed a regex defect; it was corrected and the final full suite passed.
- Target date 2026-12-21 (30 Azar 1405) still cannot be reconstructed from current repository assets: the `universe-history-2026` release has point-in-time universe snapshots only through 2026-12-15, and the two 2026-12-21 scanner runs failed before artifacts. The importer is ready for a verified external OHLCV CSV.


## Legacy history-route diagnostics — 2026-12-24

- PR #170 regression run `51621248212`: **398 passed**.
- PR #170 dual-OS route diagnostics run `51621248165`: both Ubuntu and Windows probe jobs completed successfully.
- The additional legacy TSEv2 HTTP MarketWatch, legacy per-instrument HTTP history, and HTTPS members-chart history endpoints all returned HTTP 0 / curl timeout on both runner OSes. DNS resolved, but TCP connection did not establish. These routes therefore do not provide an alternative from GitHub-hosted runners.
- Plain HTTP remains diagnostic-only and is not approved for production use even if it becomes reachable.
- Main post-merge deterministic regression run `51621778332`: **398 passed** on `4679628da50fa03240c9a765b89175d24589d2ae`.
- Post-merge main dual-OS diagnostics run `51621778162` was running at this checkpoint; inspect for final status.
- PR #169 historical importer is merged. For 2026-12-21 (30 Azar 1405), no target-day OHLCV data is archived: the point-in-time universe release stops at 2026-12-15 and the 21 Dec full scans failed before producing artifacts. The importer awaits a verified OHLCV CSV.


## Technical winner feature evidence gate — 2026-12-24

- PR #172 merged as `d493ab5365580d90ca735aba7ccdf930e5f1119d`.
- Adds a shared `replication_candidates` output to `summarize_winner_feature_associations`, therefore it flows into both the shortlist backtest report and the independent full-current-universe winner report.
- A feature can be listed only when the same direction is supported in at least 3 required horizons, with at least 200 observations and 20 qualifying cross-sectional dates per horizon; absolute mean daily Spearman >=0.02; matching feature-quintile forward-return spread and direct forward-winner/loser feature-value difference; and >=55% directional consistency across daily IC and spread.
- Candidate records are explicitly `replication_candidate_only`; they set `live_score_affected=false` and `weight_change_approved=false`. This is a research shortlist for fresh independent replication, not an automatic scoring change or win probability.
- Added tests cover persistent cross-horizon positive evidence and insufficient date samples. PR regression run `51623355055`: **400 passed**. Main post-merge regression `51623596515` and investor freshness check `51623596580` were queued at the time of this update; verify their final results.
- Main commit at this checkpoint: `d493ab5365580d90ca735aba7ccdf930e5f1119d`.
- Current full-market winner data is still unavailable because the live TSETMC MarketWatch route is inaccessible from GitHub runners. Therefore no empirical feature can yet be named as a validated winner predictor and no production score weights have been changed.
- Remaining evidence gaps before any score impact: fresh successful full-universe data, point-in-time historical universe, verified corporate-action and block/cancel volume handling, regime-stratified replication, and a fresh untouched holdout. Do not promote candidates to score weights until those are met.


### Post-merge verification update — 2026-12-24

- Main post-merge deterministic regression run `51623596515`: **400 passed** on merge commit `d493ab5365580d90ca735aba7ccdf930e5f1119d`.
- Investor Report Freshness run `51623596580` on the merge commit and `51623718418` on the latest documentation commit both completed successfully. These checks do not constitute a fresh market scan or refresh the stale investor PDF.
- Latest main SHA after documentation checkpoints: `8a6773ef0106c55c330e7034d12d3be49473a41a`.
- Open PR audit: only #54 remains open; it is the separate options project. No open Tehran scanner PR remains.
