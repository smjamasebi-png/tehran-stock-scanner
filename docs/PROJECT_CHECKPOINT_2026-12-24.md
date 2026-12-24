# Verified project checkpoint — 2026-12-24

Repository: https://github.com/smjamasebi-png/tehran-stock-scanner
Default branch: `main`
Checkpoint is based on observed GitHub Actions results; do not infer live market-data availability from successful unit tests.

## Merged changes

- PR #133 — merged as `444b2af6599f563e797f25935121f3a1caaf6c8f`.
  - Adds point-in-time, descriptive winner/loser technical-feature research to backtest reports.
  - Does not change live technical scoring, score weights, candidate ranking, entry gates, or trade decisions.
  - Research remains limited by shortlist/survivorship bias and incomplete corporate-action and canceled/block-volume certification.
- PR #134 — merged as `05adc09c56b3ed656ba7427ce520ec5ada67344c`.
  - Adds bounded, read-only diagnostics for the official TSE web gateway.
  - Does not authorize the gateway as a production fallback.
- PR #135 — closed without merge as redundant.
  - No BRSAPI request or integration was added. Do not contact or integrate BRSAPI without written provider authorization and explicit user approval.
- PR #136 — merged as `6111f998c35bff843ff7dcd617116bdc30a0be56`.
  - Corrects runner OS reporting and captures DNS, TCP-connect, TLS-handshake timing and remote IP in route diagnostics.
- PR #137 — merged as `20f0ba120b24719d2fcdea503c1bbf5499fd4b34`.
  - Adds read-only connectivity controls to `api.github.com` and `www.tsetmc.com`.
  - These controls are diagnostic only and are not market-data fallbacks.

## Verified tests

- On main commit `6111f998c35bff843ff7dcd617116bdc30a0be56`, PR Regression Tests run `51514069088` completed successfully: **371 passed**.
- On PR #137 head `13c7b1cd9044953eea2a1b3057a8137b480bf3c1`, run `51514194653` completed successfully: **372 passed**.
- After PR #137 merge, main regression run `51514496583` was queued/in progress at checkpoint time; inspect it before claiming the merged head passed.
- The earlier post-PR133 main run `51513345451` succeeded with 369 tests.

## Market-data connectivity findings

- Full scanner run `51509314245` failed before acquisition. Runner telemetry showed ample memory and disk; this was not a RAM/disk exhaustion failure.
- Corrected route diagnostics were executed on Windows and Ubuntu.
- On both platforms, the TSETMC CDN, legacy TSETMC endpoint and official `webgw.tse.ir` endpoints failed to establish usable TCP/HTTPS connections. The `cdn10.tsetmc.com` mirror also failed DNS resolution.
- PR #136 diagnostics captured more detail:
  - `cdn.tsetmc.com` and `webgw.tse.ir` DNS lookups completed, but `remote_ip` was null, `tcp_connect_seconds=0`, and TLS did not start before timeout.
  - `cdn10.tsetmc.com` did not resolve.
- PR #137 Ubuntu control probe succeeded against `https://api.github.com/` (remote IP `140.82.114.5`, TCP about 0.069s, TLS about 0.121s), while TSETMC routes and `www.tsetmc.com` still failed to establish TCP.
- This points to a destination-specific network-path problem from the GitHub-hosted runner, not a general HTTPS outage on that runner. It does **not** prove geoblocking or intentional filtering.
- PR #137 Windows matrix job was queued at the time of this checkpoint. Post-merge diagnostics run `51514496485` was also queued/in progress. Inspect both before claiming Windows control-probe parity.
- Web documentation found in community-maintained repositories also describes `webgw.tse.ir` as IP-restricted to Iran; this is third-party documentation, not authoritative proof. Do not promote any alternate endpoint without fresh, repeated, identity/coverage/freshness/price-semantic validation.

## Production safeguards retained

- Main scanner remains separate from the Apall/اهرم options project.
- No stale/cached quote may be represented as live.
- No valid new scanner shortlist, buy signal, or investor PDF exists from failed source-acquisition runs.
- Technical scores remain uncalibrated research scores; `entry_review_enabled=false` remains in force until independent validation.
- Missing data is not a negative score.
- Preserve exact `ins_code` identity; do not infer stock identity from ticker-only matches.
- Fixed user-approved fund universe remains exact code + normalized ticker: 8 equity, 2 saffron, 5 leveraged; `رشد` excluded.
- Scanner workflow retains manual `workflow_dispatch` and scheduled runs at 11:00 and 13:30 Tehran time; scanner step limit 30 minutes and job limit 40 minutes.
- No paid hosting/services. No changes to trading logic were made in PRs #134–#137.

## Immediate next actions

1. Inspect post-merge runs `51514496583` (regression) and `51514496485` (Windows/Linux diagnostics), plus the queued Windows leg from `51514194747`.
2. Run the full scanner from GitHub Actions on `main` using the existing manual `Run workflow` control. The currently available GitHub connection can inspect runs and logs but does not expose a workflow-dispatch action; a repository user must initiate this manual run.
3. Inspect the resulting artifact and logs. If TSETMC access still fails, do not produce a live scan. The remaining blocker is runner-to-TSETMC network reachability; a permitted execution environment with access to the official endpoints or a provider-authorized feed is required.
4. After a successful acquisition, audit raw `yVal=300` coverage against regular and special-market outputs by exact `ins_code`, then run walk-forward backtests and review the standalone Persian investor PDF.
5. Update this checkpoint with new verified run IDs and outcomes.

## Change-control

The user authorized necessary merges in the 2026-12-24 continuation. Continue to merge only after inspecting changes and passing required checks. Keep BRSAPI prohibited absent written authorization and explicit approval. Never present unverified diagnostics as proof of production readiness.


## Addendum — post-merge verification (2026-12-24)

After this checkpoint was first committed:

- PR #137 Windows matrix job completed successfully in run `51514194747`. The GitHub API connectivity control succeeded; TSETMC CDN, old TSETMC, official web gateway, and TSETMC website control did not establish TCP. The CDN mirror still failed DNS.
- Post-merge main diagnostics run `51514496485` completed successfully on both Ubuntu and Windows. Both operating systems reproduced the same destination-specific pattern:
  - GitHub API HTTPS control connected successfully.
  - Main TSETMC CDN and official web gateway DNS lookups completed, but `remote_ip` remained null, TCP connect time remained zero, and TLS did not start before timeout.
  - `www.tsetmc.com` likewise failed to establish TCP.
  - `cdn10.tsetmc.com` did not resolve.
- Post-merge main regression run `51514496583` completed successfully: **372 passed** on main commit `20f0ba120b24719d2fcdea503c1bbf5499fd4b34`.
- PR #138 (this checkpoint document) merged as `d3686c1cf2efc7663a762793505bc42e632e16cd`; its PR regression run also completed successfully with **372 passed**.
- The latest full scanner has still not been manually dispatched after these merges. No valid live quotes, shortlist, investor PDF, or buy signals have been produced from the failed connectivity attempts.

The immediate next blocker remains unchanged: a user must manually start **Actions → Tehran Stock Scanner → Run workflow → main** because the connected GitHub action interface available to this session can inspect and manage PRs/runs but cannot issue a workflow-dispatch request. Inspect the new run and its artifact before reporting any scan result.


## Addendum — PR #140 and winner-feature causality hardening (2026-12-24)

### PR #140 — merged
- Merged to main as `39e3b188b6ec94b436ca22d3fca070b695bb3b21`.
- Adds bounded read-only diagnostics for the official TSETMC REST documentation candidates and a public third-party candidate endpoint.
- Main post-merge deterministic regression run `51531546869` succeeded: **374 passed**.
- Main post-merge route diagnostics run `51531546829` succeeded on Ubuntu and Windows.
- Both operating systems reproduced the TSETMC destination-connectivity failures: CDN, legacy endpoint, official web gateway, REST docs and `www.tsetmc.com` did not establish usable TCP/HTTPS; `cdn10.tsetmc.com` failed DNS.
- MajidAPI endpoints were reachable at transport level but returned **HTTP 401** for both stock list and last trading day, with a JSON error response. It is not a usable free source without authorized access; do not integrate or assume access.
- No production data adapter, scoring, entry logic, credentials, proxy, paid provider or BRSAPI integration was added.

### PR #141 — merged
- Merged to main as `84f91472c98757116ff95b13ae34578407ea8b08`.
- Test-only change expands prefix-causality checks to every output column from `calculate_indicators` at six historical cutoffs.
- This specifically protects the winner/loser technical-feature research from future-data leakage when backtests precompute indicators over full history and slice historical prefixes.
- PR regression run `51531920281` succeeded: **375 passed**.
- Post-merge main regression run `51532070822` completed successfully: **375 passed**.
- No indicator formula, live score, score weight, ranking, entry gate, or market-data source was changed.

### Winner/loser technical research — current status
- `data/winner_feature_research.py` compares same-date, same-horizon forward-return winners and losers against their point-in-time technical component values, alongside feature-quintile return spreads and daily/pooled rank associations.
- The report uses the outer chronological holdout boundary from `chronological_holdout_validation`; training/holdout separation is enforced by signal date and exit-date embargo upstream.
- The minimum daily cross-section remains 10 distinct symbols; descriptive sample thresholds remain 30 observations and 10 cross-sectional dates by default.
- Research remains shortlist-based and subject to survivorship/selection bias, unverified corporate-action adjustments, and incomplete block/canceled-volume reconciliation. It is descriptive, not causal or probability-calibrated.
- No live scoring weights or entry decisions have been changed. Keep `entry_review_enabled=false` until independent, sufficiently broad, multi-regime validation is complete.

### Current blocker and next actions
1. Do not repeatedly re-run the full scanner while GitHub-hosted runners cannot reach official TSETMC endpoints; no valid live scan or investor PDF can be produced from these failed acquisition attempts.
2. Do not adopt MajidAPI unless a legitimate no-cost access path is confirmed and the provider terms, full universe coverage, exact instrument identity, OHLCV history, price units, timestamps and multi-session freshness are independently validated.
3. Inspect main regression run `51532070822` before recording post-PR141 main test status.
4. Continue technical winner research only with leakage guards, sufficient cross-sectional sample sizes, separate stock/fund universes, and untouched holdout review; do not fit live weights from the current shortlist-biased data.
5. The available GitHub connector can inspect runs and manage PRs but has no workflow-dispatch action. A user must manually start Actions → Tehran Stock Scanner → Run workflow → main only after a validated data route exists.


## Addendum — PR #142, #143 and #145 (2026-12-24)

### PR #142 — merged
- Documentation-only checkpoint merged as `56ece3716387ad2ed5df7d46d103e24134c07288`.
- Its regression run `51532188918` passed **375 tests**.
- Main post-PR141 run `51532070822` also passed **375 tests**.

### PR #143 — merged
- Merged as `267c0ab9192c4579285eb7f8757be83d4b15225d`.
- Winner/loser research now collapses repeated signal rows to one averaged observation per symbol, signal date and horizon.
- The report audits raw rows, deduplicated observations and collapsed duplicate rows.
- Upper-quintile percentile boundary is strict (>0.80); lower quintile remains <=0.20. This prevents a 10-symbol cross-section from treating three names as the top quintile.
- Added tests for duplicate-row invariance and for preventing repeated signals from faking the minimum 10 independent symbols.
- Final PR regression run `51532891078`: **376 passed**.
- Main post-merge regression run `51533224923`: **376 passed**.

### PR #145 — merged
- PR #144 was closed as superseded because it was based on the pre-PR143 main branch. PR #145 reapplied the extension on current main.
- Merged as `3f02d122f78145164902900ae68eb318a7f0527d`.
- Full-current-universe technical validation now retains point-in-time technical component snapshots from every score-ready signal.
- It runs winner/loser feature analysis only on the outer chronological holdout boundary and exports:
  - `reports/technical_universe_winner_feature_research.json`
  - `reports/technical_universe_winner_feature_research.csv`
- The full-universe validation artifact upload step now includes both files.
- The report explicitly states its universe: all regular common stocks in the latest MarketWatch snapshot, score-ready observations only. It remains exposed to survivorship bias because historical point-in-time constituents are not reconstructed.
- PR regression run `51533520519`: **377 passed**.
- Main post-merge regression run `51533718611` was queued when this addendum was written; inspect before recording its result.

### Winner research governance — updated
- Cross-sectional unit is one symbol/date/horizon, not one signal event.
- A minimum of 10 distinct symbols is enforced after duplicate collapse.
- Feature comparisons remain descriptive, use the outer chronological holdout, and are not calibrated win probabilities.
- Current-universe extension reduces shortlist-selection bias but does not remove current-constituent survivorship bias; score-unready observations are excluded.
- No live technical score weights, candidate ranks, entry gates, or probability claims have changed. Keep entry review disabled until point-in-time universe, multiple market regimes, corporate-action handling and execution costs are independently validated.

### Remaining blockers and next steps
1. The live scanner still cannot acquire official TSETMC MarketWatch data from GitHub-hosted Ubuntu or Windows runners. Do not retry the full scanner repeatedly until a lawful, no-cost, independently validated data route exists.
2. MajidAPI remains unusable as a free source in the tested configuration: both candidate endpoints returned HTTP 401. Do not integrate without verified legitimate free access and complete provider/coverage/freshness/identity validation.
3. No current live scanner output, investor PDF, or actionable buy list exists from the failed acquisition runs.
4. The full-universe winner report will be generated automatically only after a successful scan produces the MarketWatch snapshot artifact and the independent universe-validation job runs.
5. The GitHub connector available here cannot dispatch a workflow. After a validated data route exists, manual start remains Actions → Tehran Stock Scanner → Run workflow → main.


### Stale pull-request cleanup (2026-12-24)
- Closed PR #47 and PR #48 as superseded. Their old branches were 249 and 238 commits behind main and diverged; the maintained fund-universe, market classification/metadata, investor presentation, live-quote and multi-horizon modules plus tests already exist on main. They were not merged to avoid restoring obsolete workflow/scanner behavior.
- Closed PR #1 as superseded. Its conservative trade-history helper and tests are already present on main as `data/trade_data.py` and `tests/test_trade_data.py`; no stale branch merge was needed.
- PR #54 is the separate leveraged-options project. It remains untouched and open; it is not part of the Tehran stock scanner priority.
- After cleanup, the only open PR in this repository is PR #54 for the separate options project.
- PR #145 full-universe winner feature extension merged as `3f02d122f78145164902900ae68eb318a7f0527d`; post-merge main deterministic tests run `51533718611` passed **377 tests**.
- PR #146 checkpoint update merged as `6452e81172a6ccd70e313f1f9ec3f00bc0c8188b`; its PR regression run `51533812074` passed **377 tests**.


## Five-priority execution addendum (2026-12-24)

### Priority 1 — live data source: still blocked, no unsafe fallback
- Repeated route diagnostics now also include Tindex API connectivity.
- PR #148 merged as `7c56725e181726d4c4fab8d5625534204286176d`.
- PR regression run `51535548898`: **378 passed**.
- Market Data Route Diagnostics run `51535548689`: Ubuntu and Windows jobs both completed successfully.
- Both runners can reach Tindex API host but unauthenticated `/api/public/categories` returns HTTP 401, as documented. This only proves host connectivity; it does not supply data.
- Tindex documentation states a user-owned free developer token is required, with 3 requests/minute and 300 requests/day. Its compact indicator history is limited to 100 days. The accessible docs do not establish that its stock endpoints can supply complete 700+ stock OHLCV history under those quotas. Do not integrate without endpoint, coverage, cost-per-scan and multi-session validation.
- MajidAPI stock and last-trading-day endpoints returned HTTP 401 on both runner OSes.
- TSETMC CDN, mirror, legacy, official WebGW and REST docs endpoints remained HTTP 0/timeouts on both runner OSes. GitHub API remained HTTP 200.
- No production fallback approved. No paid provider, proxy, BrsApi, cached quote masquerading as live data, or secret in repository.

### Priority 2 — technical winner research
- Deduplication is merged: one averaged observation per symbol/date/horizon; upper quintile is strict >0.80 and lower <=0.20; minimum 10 distinct symbols per daily cross-section.
- Full-current-universe winner feature JSON/CSV are generated from the outer chronological holdout of the independent technical-universe validation.
- Scope is all regular common stocks in the latest MarketWatch snapshot, score-ready observations only. Current constituents are not reconstructed point-in-time, so survivorship bias remains.
- Research remains descriptive and cannot modify live score weights or entry gates. Signal quality is not a calibrated probability.

### Priority 3 — market and fund universe
- Scanner obtains all typed MarketWatch rows and writes raw coverage audit grouped by flow and yVal, with missing/duplicate IDs explicitly reported.
- Coverage status remains `observed_not_completeness_certified`; the code does not claim that raw feed coverage equals all exchange-listed companies.
- Regular common stocks (yVal=300) are separated from rights, facility rights, funds and other instruments; market-3 variants remain separately classified/audited.
- Fixed fund list is 15 exact code+symbol pairs: 8 equity, 5 leveraged, 2 saffron. Arabic/Persian yeh/kaf are normalized; missing, duplicate or mismatched identities fail closed.

### Priority 4 — investor report
- Separate optional workflow downloads a completed scan artifact, generates the Persian investor PDF, charts, per-symbol narrative, horizon plans and CSV outputs.
- Publication requires all selected histories, charts and candidate cards plus verified RTL shaping. Partial reports are retained for diagnosis but are not published as latest.
- No actual investor PDF is available until a successful live scan provides its source artifact.

### Priority 5 — operations and verification
- Manual workflow_dispatch and two scheduled runs are preserved.
- Main scan job timeout is 40 minutes; scanner step timeout is 30 minutes. Independent universe validation is separately bounded to 45 minutes.
- Main scan archives and uploads artifacts, then queues independent backtest and investor-report workflows only on successful scan.
- PR #148's full deterministic suite passed 378 tests; both Ubuntu and Windows route diagnostic jobs completed successfully.
- The most recent full scanner run `51515121132` failed before producing usable reports because MarketWatch acquisition timed out; the universe-validation and investor-report jobs were skipped. Do not claim a current live report exists.

### Remaining external dependency
A free data provider must be identified and independently validated, or a legitimate TSETMC-accessible execution environment must become available. The only possible user-side next step worth evaluating is a free Tindex developer token, but even with a token the published free quota and 100-day indicator-history cap may not meet the scanner's full-universe needs. Never paste the token into chat or source code; if endpoint/quotas are proven adequate, store it as a GitHub Actions repository secret and test it only in a diagnostic workflow first.


## Market closure versus transport diagnostics addendum (2026-12-24)

- PR #150 merged as `0a711c3e7a5d7bc2fda020ed96503e840d414862`.
- PR regression run `51539880093` completed successfully: **379 passed in 21.34s**.
- Route diagnostics run `51539880393` completed successfully on both Windows and Ubuntu. The diagnostics workflow's success means probes completed and artifacts uploaded; it does not mean market-data hosts were reachable.
- Both OSes recorded HTTP 200 from `api.github.com`, HTTP 401 from unauthenticated MajidAPI and Tindex controls, and HTTP 0 / transport-unreachable for TSETMC CDN, CDN mirror (DNS failure), legacy host, official WebGW and REST docs. All three official WebGW probes timed out on both OSes.
- This diagnostic confirms that a closed exchange is not the cause of the DNS/TCP failures. A closed market can explain no current-session trades, but a healthy endpoint should still return a timestamped previous-session snapshot. The route failure is independent.
- Historical run `46725914984` (2026-12-01) successfully received a 3,930-instrument MarketWatch snapshot, but subsequent daily-history requests to TSETMC timed out. This proves TSETMC connectivity problems predate 24 December and were endpoint-specific at that time.
- Runs `51509314245` and `51515121132` on 24 December failed earlier at MarketWatch acquisition, before producing a usable investor report.
- New connectivity classification is now merged: `transport_unreachable`, `http_reachable_auth_required`, `http_reachable_access_denied`, success, redirect, client error and server error. It explicitly prevents HTTP 401 from being described as a network outage.
- No production source, score, entry rule, workflow schedule, secret, paid API, proxy or BrsApi change was made.
- Next live-market validation should run on the next scheduled Tehran session: one pre-open route/data-date check, one intraday MarketWatch attempt, and one post-close historical data attempt. Record source timestamps and row/unique-ID coverage. Do not publish a live ranking or PDF if any required acquisition gate fails.
