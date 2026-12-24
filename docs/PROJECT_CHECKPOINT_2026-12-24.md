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
