# Project handoff — Tehran Stock Scanner

Last verified: 2026-12-02
Repository: https://github.com/smjamasebi-png/tehran-stock-scanner

## Stable checkpoint

- Last verified successful full-market run: **Run 117**
- Run URL: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46936208806
- Scanner branch: `feature/investor-ready-multihorizon-report`
- Exact tested commit: `b0dbc2e2991efec3ae4dbb489d12aafa6c7b7c02`
- Backup branch created: `backup/stable-2026-12-02-run117`, pointing to the exact tested commit above.
- Do not develop directly on `main` or move the backup branch. Make changes on a separate feature branch, test them, and compare before any promotion.

## What Run 117 verified

- Full scan completed successfully; 176 tests passed.
- 641 market instruments observed; 476 scored; 224 strong; 192 watch; 165 insufficient history; 0 scanner errors.
- 15 selected funds scanned and scored; no verified NAV feed was included.
- 20 stock charts and 15 fund charts were present and validated.
- Investor chart pack: 19/20 validated; `شلعاب` was unavailable because indicator history was not retained/available.
- `ready_for_entry_review_10.csv` had 0 rows. This is not a buy signal: no instrument passed all entry filters.
- Top-20 stock candidates were marked `wait_for_deeper_pullback`; breakout/retest levels are conditional references, not executable orders.

## Current selected universe

- Equity fund method: fixed.
- Saffron funds: نهال، سافرون.
- Leveraged funds: اهرم، دوایکس، نارنج اهرم، موج، توان.
- Total configured funds: 15. Exact instrument-code matching is used; do not replace it with fuzzy name matching.
- `کاذر3` is confirmed by the user as TAL and must not enter the ordinary stock scoring path. Other suffix-3 instruments must not be excluded without trusted market metadata.

## Important known limitations — do not report as resolved

1. Canceled-trade reconciliation is incomplete; unknown/canceled rows must be disclosed and not silently counted as valid volume.
2. Block-trade reconciliation is not verified; keep block trades separate from regular market volume.
3. Corporate-action adjustment feeds are source-reported/unverified; historical returns/backtests around capital increases, splits and dividends need caution.
4. Codal/fundamental enrichment is disabled by default (`SCANNER_ENABLE_CODAL=false`) and must not block the technical scan.
5. Verified NAV feed is not connected.
6. Market metadata classification for the remaining suffix-3 instruments is pending.
7. Investor chart history for شلعاب needs recovery.
8. Walk-forward validation must be integrated into investor-facing evaluation and checked for leakage, survivorship, costs, and cancellation-history limitations.
9. Signal quality is not a calibrated probability of profit. Elliott counts are heuristic and must never be forced.
10. No current candidate should be presented as a guaranteed buy or guaranteed return.

## Execution

### Ask ChatGPT to review/continue

In a new ChatGPT conversation, paste this request (the repository itself remains the source of truth):

> Continue the Tehran Stock Scanner from the GitHub repository. First read docs/PROJECT_HANDOFF.md and README.md. Preserve main and backup/stable-2026-12-02-run117. Work only on a new feature branch, inspect the latest workflow runs and artifacts, make one bounded improvement at a time, run tests, and report exact commit/run links and remaining limitations. Do not incur paid services or request secrets.

### Manually run a full scan on GitHub

1. Open https://github.com/smjamasebi-png/tehran-stock-scanner/actions/workflows/full-universe-scanner-diagnostic.yml
2. To test the newest scanner code and compact archive job, choose branch `feature/investor-ready-multihorizon-report` in the workflow branch selector, then select **Run workflow**. This branch's workflow checks out itself and has no `scanner_ref` input.
3. To run the currently published default-branch workflow instead, choose `main`; its `scanner_ref` input can select a scanner branch, but it does not yet include the new archive job.
4. Start the run, then open the run entry and inspect test results, scan output, and (for the feature-branch run) the archive job.

The workflow keeps `workflow_dispatch` and accepts a scanner branch/tag. The current ChatGPT GitHub connection can inspect runs and artifacts but does not expose a workflow-dispatch action; if that remains true, the user must press **Run workflow** in GitHub. Do not claim a run was started unless a new run ID is visible.

### Schedule

The default-branch `.github/workflows/full-universe-scanner-diagnostic.yml` defines four Tehran-time runs (09:15, 10:15, 11:15, 12:15) Saturday–Wednesday. As of 2026-12-02, no `schedule` event was yet listed for this specific workflow; older scheduled runs belong to the legacy `.github/workflows/main.yml` and must not be mistaken for a full-universe scan. A configured cron is not proof that a scheduled run occurred: verify the workflow path and event. Manual dispatch must remain available when schedule times are changed.

## Report retention and archive integrity

- The feature-branch full-scan workflow uploads diagnostic artifacts with `retention-days: 90` (subject to the repository's configured maximum) and reports the report-directory file count and byte size.
- After a successful scan, a separate least-privilege job builds a compact snapshot from selected report fields and appends it to the `history-archive` branch.
- Monthly JSONL segments are capped at 5 MiB; additional segments are named `YYYY-MM.part-0002.jsonl`, etc. This prevents a single monthly file from growing without bound.
- `LAST_UPDATED.json` records record count, segment count, latest run ID, and total archive bytes. The archive has a 500 MiB safety ceiling and a warning threshold at 300 MiB. This is a guardrail, not unlimited storage; export/compress/rotate older history before reaching the ceiling.
- Before append, the tool requires the main scan summary, inventories expected report files (missing/empty/size/row count), validates every JSONL record, schema version, timestamp and unique run ID, and rejects corrupt records or manifest mismatches. Repeated run IDs are idempotent and do not create duplicate records. Each bounded segment is replaced atomically to avoid partial JSONL writes.
- After append and push, the workflow clones the archive branch, verifies it again, restores the latest snapshot to a temporary file, and parses the restored JSON.
- Scan and archive outcomes are reported separately. An archive failure remains visible as a failed job, while the successful scan artifact remains independently accessible.
- The archive excludes PNG charts, raw API payloads, logs, transient progress files, credentials, and unselected bulky analysis fields. The Run 117 data produced an 85,742-byte snapshot in a local format check; actual size varies by scan.
- The archive branch is separate from `main`; it is created by the first successful archive job. Existing Run 117 is not automatically backfilled.
- Operational instructions and recovery commands: [docs/ARCHIVE_OPERATIONS.md](ARCHIVE_OPERATIONS.md).
- The archive job uses the run-scoped `GITHUB_TOKEN` with `contents: write` only for that job; the scan job remains `contents: read`. No personal token or paid service is required.
- The new archive flow is not considered production-verified until a real feature-branch Actions run succeeds, the archive branch exists, and the post-push recovery step passes.

## Cost and security rules

- User has no budget for paid services. Do not add paid APIs, paid hosting, paid data feeds, or paid Actions dependencies.
- Do not commit credentials, API tokens, passwords, private keys, or personal account data. Never ask the user to paste secrets into chat or public files.
- Keep Codal optional and bounded; avoid unbounded retries or expensive parallel workers.
- Do not change repository visibility, delete branches, force-push, or modify `main` without explicit approval.
- Before a significant change, create/confirm a checkpoint branch. Run tests and inspect the resulting artifact before recommending promotion.

## Useful links

- Repository: https://github.com/smjamasebi-png/tehran-stock-scanner
- Actions: https://github.com/smjamasebi-png/tehran-stock-scanner/actions
- Last successful run: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46936208806
- Manual run page: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/workflows/full-universe-scanner-diagnostic.yml
