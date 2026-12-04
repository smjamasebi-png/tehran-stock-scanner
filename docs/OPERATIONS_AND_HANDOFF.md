# Scanner Operations and Handoff

## Purpose
This repository is the durable source of truth for the Tehran Stock Scanner. Do not rely on ChatGPT conversation memory as the only record of project state. The repository, commits, workflow runs, reports, and this document preserve the work across chats, context-window limits, model changes, and device changes.

## Current integration state
- Main scanner integration branch: `integration/rebased-final`.
- Pull request: #51, targeting `main`; it must remain open until the owner explicitly approves merge.
- Latest tested scanner commit before operations hardening: `26e069c23c4e7c8e28d62bbd2f82157fb606ec5e`.
- Canceled-trade reconciliation change: canceled rows are excluded from valid volume; canceled rows alone do not block verification when valid volume reconciles with the official daily total. Unknown-status and invalid-volume rows remain blockers.
- Latest full scan before operations hardening: run #141, ID `47380820725`, result success. Artifact ID `15864897381`.
- Unit test run #278 and PR regression run #119 both succeeded.
- Operations-hardening workflow change is committed separately after run #141 and will be validated by the next push-triggered workflow. Do not describe the new telemetry, report gate, 90-day retention, or immutable archive as verified until that workflow itself succeeds.

## Runtime model and resource limits
- The scanner runs on GitHub-hosted Actions runners, not on the user's Android phone and not inside ChatGPT's memory.
- ChatGPT context/memory limits do not erase repository files, Git commits, Actions logs, artifacts, or Releases. For continuity, use this document and GitHub URLs as the handoff record.
- GitHub-hosted runner RAM/CPU/disk capacity and free Actions usage are platform-controlled and can change. A successful prior run is evidence, not a guarantee of unlimited future capacity.
- Scanner is intentionally serial (`SCAN_WORKERS=1`) and native numerical-library threads are limited to one to reduce memory/segfault risk.
- Scanner job has a 30-minute cap. The workflow job timeout is 35 minutes.
- The hardened workflow samples `/proc/meminfo`, disk usage, and top RSS processes every 20 seconds to `reports/operations/runtime_telemetry.log`. Review peak RSS and MemAvailable after each full scan.
- If the runner reports out-of-memory, inspect telemetry and reduce bounded data/cache/report workload before increasing concurrency. Never increase workers without measured headroom and regression testing.

## Output safety and retention
- Critical output validation must pass before the quick summary, release publication, or archive release can run.
- Artifact retention is configured to 90 days on the hardened integration workflow; this is still finite.
- Each successful hardened full scan creates a uniquely tagged immutable GitHub Release containing the PDF and full reports ZIP. The `latest-report` release remains the convenient latest-PDF pointer.
- Never treat an artifact upload warning, a missing PDF, an invalid JSON summary, or a failed scan as a successful investor report.
- Keep the 90-day artifact as short-term operational recovery and Releases as the longer-term archive. Periodically verify release assets and repository quota.

## Scheduling and promotion
- GitHub scheduled workflows are triggered from the default branch. A schedule added only to `integration/rebased-final` will not schedule production runs.
- The default-branch workflow currently has its own schedule. Before promoting this integration, compare its source ref and exact scanner code to the tested integration branch; do not assume that a scheduled workflow on `main` automatically runs the newest scanner.
- PR #51 must not be merged without explicit user approval. Before merge, verify all checks and the full scan on the exact PR head SHA, then ensure the default-branch schedule points at the promoted code.
- Preserve `workflow_dispatch` for immediate manual execution.
- Concurrency must not cancel an active full-market scan; use `cancel-in-progress: false`.

## Recovery checklist for a new ChatGPT conversation
1. Open this file first.
2. Check PR #51 and its exact head SHA.
3. Check the newest Full Market Regression Scan, Indicator Tests, and PR Regression Tests.
4. For a successful scan, download and inspect the artifact; check `scan_summary.json`, `live_quote_summary.json`, `decision_summary.md`, `top_20_stocks.csv`, chart manifests, PDF/HTML, volume audit, and `operations/runtime_telemetry.log`.
5. Check whether the newest successful run has a matching immutable Release and whether `latest-report` points to the same report.
6. Never claim background monitoring; only report checks actually performed in the current session.
7. Do not merge PR #51 without the user's explicit approval.

## Important analytical limitations
- Signal scores and signal-quality labels are heuristic ranks, not probabilities of profit.
- `buy_now` must remain false unless all live quote, volume audit, and entry confirmation gates pass.
- Canceled trade rows must not automatically block a symbol when valid volume reconciles, but unknown statuses, invalid volume, and unreconciled daily totals remain blockers.
- Corporate-action adjusted-price completeness, block-trade reconciliation, point-in-time historical universe membership, and Codal fundamental coverage remain limitations unless a report explicitly proves otherwise.
