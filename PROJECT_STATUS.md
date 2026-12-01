# Tehran Stock Scanner — Project Status

Last updated: 2026-12-01 (UTC)
Repository: https://github.com/smjamasebi-png/tehran-stock-scanner

This file is the handoff record for continuing work across ChatGPT conversations.
Update it whenever a meaningful task, decision, test, or repository state changes.

## How to resume in a new conversation

1. Open this file first:
   https://github.com/smjamasebi-png/tehran-stock-scanner/blob/main/PROJECT_STATUS.md
2. Read the latest commit and the relevant workflow run before changing code.
3. Continue from the section **Next actions**. Do not repeat completed work.
4. Preserve all decisions and constraints below.
5. At the end of each work session, update this file with verified results, commit IDs, workflow run IDs, and the next action.

Suggested first message in a new conversation:

> Continue the Tehran Stock Scanner project from PROJECT_STATUS.md in
> smjamasebi-png/tehran-stock-scanner. Read the current file and verify the
> repository's latest commit, open PRs, and relevant GitHub Actions runs before
> making changes. Preserve all constraints in the status file. Do not assume a
> test passed unless you inspect its run result.

## Project goal

Build a robust, professional scanner for the Tehran Stock Exchange and related
markets, using TSETMC data and reliable fallback/validation paths. The scanner
should produce research candidates, not automatic orders.

## User-approved scope and requirements

- Technical analysis: indicators, price action, classical patterns, heuristic
  Elliott-wave candidates, Fibonacci, divergences, support/resistance, channels,
  entry zones, stops, targets, risk/reward, and signal-quality scoring.
- Fundamentals: verified financial statements, Codal disclosures, and production
  and sales reports. Missing or incomparable data must remain unavailable, not
  silently become a zero score.
- Market and risk context: market regime, breadth, relative strength, liquidity,
  volume, investor participation, and multi-horizon history.
- Corporate actions: capital increases, splits, dividends, and adjusted-price
  limitations must be disclosed; unverified adjustments must not be presented
  as certified total-return history.
- Trade data: separate regular trades from block trades; distinguish exact
  duplicate rows from conflicting rows; audit canceled and unknown-status rows;
  reconcile against daily reference volume before using volume-based signals.
- Funds: retain only the user's requested fund groups — equity funds, leveraged
  funds, and saffron funds. Do not remove all funds from the scanner.
- Execution: scanner workflow maximum runtime is 30 minutes.
- Output should clearly distinguish top candidates, ready-for-entry review,
  watchlist, and no-entry/insufficient-evidence cases. Report conditional entry
  and exit zones, stop, targets, risk/reward, and signal quality where supported.
- Do not claim a signal is actionable when its underlying market data is
  incomplete, canceled, or unreconciled.

## Repository and change-control constraints

- Repository: `smjamasebi-png/tehran-stock-scanner`.
- The last verified default-branch commit observed on 2026-12-01 was
  `1a5ee556adcaff335223361d4c94d2536bb57583`:
  `Stabilize scanner with serial symbol and volume-audit execution`.
- This commit set scanner symbol/fund processing to serial execution
  (`SCAN_WORKERS = 1`) and volume-audit execution to one worker. This is a
  stability mitigation, not proof that the native segmentation fault is fixed.
- A prior user instruction restricted a specific task to changing only
  `data/indicators.py`. That instruction applied to that task; do not modify
  that file casually or as part of unrelated work.
- The user previously required PR #1 to remain open and unmerged. Preserve this
  until the user explicitly changes the instruction.
- Trade-history investigation work was conducted on the experimental branch
  `fix/trade-history-deduplication`; it is not assumed to be integrated into
  the default scanner branch. Keep experimental work separate unless explicitly
  approved.
- Do not merge experimental changes into the default branch without explicit
  approval.
- When editing code, provide the exact path and complete replacement content
  for the changed file as part of the handoff, unless the user explicitly asks
  for a different editing workflow.

## Trade-history investigation — known findings

### Earlier 33-case review

The prior investigation recorded:
- 32 of 33 samples had raw volume above the daily reference, with exact
  duplicate removal explaining most of the difference.
- Two residual examples were recorded for further investigation:
  - خساپا, 1405/09/07: difference 20,000
  - شبندر, 1405/09/08: difference 2,280
- These residuals were suspected to relate to canceled trades, but this was
  not proven solely by the discrepancy.

### Repeated trade identifiers

A diagnostic change inspected repeated `nTran` groups field-by-field. It was
explicitly diagnostic: repeated `nTran` values must not automatically be
deduplicated when the rows have conflicting fields.

Relevant experimental-branch commit:
- `a87e752124cb1d01c0a7787207c11178b970e006`
- Message: `Add field-level audit for repeated trade identifiers`

### Live audit batch

A live audit batch completed successfully:
- Workflow run: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46417554838
- Branch: `diagnostic/tsetmc-live-audit-batched`
- Commit: `e37ba9538f0baeba9816a9123a1069bf9dae905c`
- Six audited symbol/date cases; six daily-volume matches; zero mismatches;
  zero incomplete status cases; zero request errors.
- The returned `canceled` field was zero for every observed row in those six
  cases. Therefore this run validated duplicate handling/reconciliation for
  those samples, but did **not** validate detection of actual canceled trades.
- Artifact: `tsetmc-live-audit-batch` (run artifact; retention is limited).

Important: a successful six-case audit is not a replacement for the earlier
33-case integration test and does not establish that all TSETMC cancellation
states are correctly interpreted.

## Scanner stability — known findings

- A prior full scan encountered a native segmentation fault (exit code 139)
  while processing approximately 75 of 368 instruments, after about 5 minutes
  15 seconds. The precise crashing native call/library has not been conclusively
  identified.
- Several performance and stability changes have been committed, including
  reducing pandas sorting overhead, HTTP connection reuse, bounded runtime,
  and serial symbol/fund processing.
- The 30-minute workflow limit was committed as
  `0b33535c3293ed6f00ede1451742c2421ece136a`.
- The latest serial-execution mitigation is commit
  `1a5ee556adcaff335223361d4c94d2536bb57583`.
- Do not report the segmentation fault as fixed until a complete workflow run
  on the latest default-branch commit finishes successfully and logs confirm
  all intended stages completed.

## Latest known repository observations

Observed on 2026-12-01:
- Latest default-branch commit: `1a5ee556adcaff335223361d4c94d2536bb57583`.
- `scanner.py` at that commit had `SCAN_WORKERS = 1`.
- A recent diagnostic audit run succeeded, but it ran on its own diagnostic
  branch and is not evidence that the full scanner succeeded.
- The latest full scanner run on the current default-branch HEAD still needs
  to be identified and checked.
- The exact current state/head of PR #1 must be rechecked in GitHub before any
  PR-related action. It must remain open and unmerged.

## Next actions (do these in order)

1. **Verify current GitHub state before editing code.**
   - Confirm default branch HEAD and compare it with
     `1a5ee556adcaff335223361d4c94d2536bb57583`.
   - Confirm PR #1 remains open and unmerged.
   - Identify the newest full-scanner workflow run on the default branch.
   - Inspect its job steps and logs; distinguish scanner workflow from
     diagnostic audit workflows.

2. **Finish trade-history integration test.**
   - Reuse the earlier 33 real symbol/date cases where available.
   - Report per case: raw row count/volume, exact duplicate count/volume,
     repeated `nTran` groups and conflicting fields, valid volume, canceled
     volume, unknown-status volume, missing status count, daily reference
     volume, final difference, and completeness.
   - Report block trades separately; never merge block volume into regular
     volume.
   - If TSETMC does not expose a usable cancellation indicator in the detail
     endpoint, mark cancellation status as unavailable/unknown and investigate
     a reliable official source or post-market revision path. Do not infer
     canceled volume merely from a difference.
   - Preserve raw source responses or compact reproducible fixtures for
     regression tests.
   - Do not deduplicate conflicting `nTran` rows without evidence.

3. **Diagnose the native crash.**
   - Use the serial execution trace to identify the last completed instrument
     and exact operation before any crash.
   - Record Python and native-library versions in the workflow logs.
   - Run focused reproductions around the failing operation before changing
     dependencies or disabling analysis features.
   - Keep the workflow timeout at 30 minutes.

4. **Validate the full scanner after stability changes.**
   - Require a completed successful run on the latest default-branch commit.
   - Confirm stock scan, requested fund groups, reports, and diagnostics all
     complete and expected output artifacts are present.
   - Check that zero/missing market-watch prices are not treated as real zero
     prices when valid history or fallback data is available.

5. **Update this file after every milestone.**
   - Add commit SHA, workflow run URL, conclusion, tested scope, and remaining
     limitations.
   - Keep the first section's new-conversation handoff instructions accurate.

## Important interpretation rules

- A green diagnostic workflow does not mean the full scanner passed.
- A volume match after exact duplicate removal does not prove canceled-trade
  handling works.
- A missing cancellation flag is not equivalent to a confirmed valid trade.
- A successful run on an experimental branch does not validate default branch.
- A timeout or exit code 139 is a failure even if earlier stages succeeded.
- Preserve uncertainty explicitly; never turn unverified evidence into a
  confirmed market-data fact.


## Follow-up verification — 2026-12-01 (after the prior handoff)

Verified directly in GitHub:
- Default-branch HEAD remains `f6c41517d88630e929c209eb356814271b027c96`
  (the handoff-documentation commit). The immediately preceding code commits
  are:
  - `a40b3141ce7efc0c27b377200b177633c206bd3a` — avoid redundant pandas
    sorting in `data/advanced_analysis.py`.
  - `64af329a0ac6a3a5c64caaa920688974fc0315c1` — add two tests for the
    ordered-history fast path and unordered-history sorting.
- The current `data/advanced_analysis.py` contains the conditional sorting
  implementation, and `test_advanced_analysis.py` contains both tests.
- The tests are present in the repository, but no test execution result was
  verified during this follow-up. Do not report them as passed.
- PR #1 is still **open, draft, and unmerged**. Its head is
  `fix/trade-history-deduplication` at
  `59dd6c5e2992a92e526ca6365ff43f27b5711e27`. Preserve this state.
- The available GitHub Actions connector operations in this session can fetch
  jobs/logs for a known run ID, but do not expose a repository-wide workflow-run
  listing or workflow dispatch operation. Therefore the newest full-scanner
  run ID and its result could not be independently identified here.
- The current scanner source still has serial symbol processing
  (`SCAN_WORKERS = 1`). The latest verified full-scan result is still not
  established; the prior exit-code-139 failure remains unresolved.

Next action:
- Obtain the newest full-scanner run ID from the Actions page (or an existing
  run link), then inspect its jobs and complete logs. Separately run
  `python -m pytest -q` (or the repository's configured test command) on the
  current default-branch checkout and record the actual result. If the run
  still exits 139, use the emitted `SYMBOL_STAGE` breadcrumbs to identify the
  last completed instrument/stage before attempting another code change.
