# Tehran Stock Scanner — Project Status

Last updated: 2026-12-18 (UTC; see latest chronological checkpoint at end of file)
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

## Continuity checkpoint — 2026-12-01 (run 102)

This section supersedes earlier "latest run" statements above where they conflict.

### Verified repository state
- Default branch HEAD: `3ed4cba3ee3b472a1d15f118a4406007bfe3ac4b`
  — `Avoid native linear algebra in per-symbol pattern analysis`.
- Changed file: `data/price_patterns.py`; `_line_slope` now uses scalar
  least-squares arithmetic rather than `numpy.polyfit`.
- PR #1 remains open, draft, and unmerged:
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/1
  Head: `59dd6c5e2992a92e526ca6365ff43f27b5711e27`.
- PR #4 was observed open and unmerged in the previous checkpoint. Recheck
  before any PR action. Do not merge either PR without explicit approval.
- The scoring and market-data test workflows triggered by commit
  `3ed4cba` completed successfully. These are unit/integration test workflows,
  not a successful full-market scanner run.

### Full scanner run 102 — verified failure
- Run: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46616667295
- Run ID: `46616667295`; job ID: `142535455299`.
- Commit tested: `3ed4cba3ee3b472a1d15f118a4406007bfe3ac4b`.
- Conclusion: **failure**, exit code 139 (Segmentation fault).
- TSETMC connection probe, dependency installation, and artifact upload succeeded.
- Scan had processed about 166 of 673 stock instruments when it crashed.
- Last logged instrument: `خمحركه`; last stage: `patterns_start`.
- The faulthandler emitted `Timeout (0:05:00)!` and a Python stack in
  `pandas/core/dtypes/missing.py::_isna_array`. This is the configured
  `faulthandler.dump_traceback_later(300, repeat=True)` diagnostic dump in
  scanner.py, not evidence that the GitHub job itself has a 5-minute timeout.
  The actual scanner step timeout in `.github/workflows/main.yml` is 30
  minutes (the enclosing job timeout is 40 minutes).
- The scalar slope change did **not** eliminate the crash. Do not repeat that
  hypothesis as a confirmed root cause. Investigate the pandas missing-value
  operation and the full call path in `analyze_price_patterns` /
  `data/price_patterns.py`; reproduce with the exact instrument history if
  possible. Do not remove Elliott/classical pattern analysis as a shortcut.
- Artifact `tehran-stock-screener-reports`, ID `15471552276`, uploaded
  successfully; URL:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46616667295/artifacts/15471552276
  Retention expires 2026-12-15. Inspect/download it before expiry.

### Permanent cross-chat continuity protocol
- This file, `PROJECT_STATUS.md`, is the canonical handoff source. Do not rely
  solely on chat memory or screenshots.
- At the start of every new conversation: read this file first, then verify
  current default-branch HEAD, open PRs, and latest relevant workflow run(s)
  directly in GitHub before editing.
- At the end of every meaningful work session or code/test milestone: update
  this file in the same repository with exact commit SHA, run ID and URL,
  conclusion, test scope, artifact IDs/expiry, decisions, unresolved issues,
  and the single next action. Commit the update.
- Keep a concise chronological checkpoint; do not overwrite earlier findings
  that explain why a decision was made. Mark superseded facts explicitly.
- Every code change must be committed to GitHub. Avoid uncommitted/local-only
  work. Experimental changes remain on separate branches/PRs until reviewed.
- If chat limits force a move, the user can start the new chat with:
  "ادامه پروژه اسکن بورس تهران را از فایل PROJECT_STATUS.md در مخزن
  smjamasebi-png/tehran-stock-scanner ادامه بده. ابتدا فایل را کامل بخوان،
  آخرین commit و وضعیت Actions و PRها را مستقیم بررسی کن، و دقیقاً از بخش
  Next actions / آخرین Continuity checkpoint ادامه بده. هیچ موردی را دوباره
  از من نپرس مگر واقعاً در مخزن یا سوابق موجود نباشد. هیچ PR آزمایشی را بدون
  اجازه من merge نکن."
- A GitHub checkpoint preserves project decisions, code, test evidence, and
  work state across chats; it cannot preserve the full chat transcript or
  guarantee uninterrupted tool availability. The repository record is the
  source of truth.

### Next actions — ordered
1. Download and inspect artifact `15471552276` while it is retained; record
   report contents and whether any partial output is safe/useful.
2. Trace the exact pandas call path from `analyze_price_patterns(history)`
   for `خمحركه`, focusing on `pd.to_numeric`, missing-value checks, Series
   dtypes, and any nullable/object values. Build a deterministic regression
   fixture from the failing instrument history if source data is available.
3. Reproduce the pattern-analysis call in isolation and run it repeatedly;
   capture Python/pandas/numpy versions and traceback. Change only the
   demonstrated failing operation; preserve all analysis layers.
4. Keep scanner step timeout at 30 minutes. Do not confuse the 5-minute
   faulthandler diagnostic interval with a job timeout.
5. After a focused fix, run relevant unit tests, then a full scanner run. Only
   mark stability fixed after the full scanner and required artifacts complete.
6. Resume the outstanding 33-case trade-history audit, block-trade separation,
   canceled/unknown status validation, and fund/report verification as listed
   above.

### Run 102 artifact inspection — 2026-12-01
Artifact `15471552276` was downloaded and inspected before expiry:
- Files: `scan_progress.json`, `scan_summary.json`,
  `stock_multi_horizon_diagnostics.csv`, `top_candidates.csv`.
- Progress checkpoint: 166/673 common-stock instruments completed, 507 pending,
  elapsed 283 seconds, estimated 864.5 seconds remaining at the last heartbeat.
- Partial summary generated at 09:32:35 UTC reports 150 market instruments,
  108 scored, 48 strong, 45 watch, 42 insufficient-history, 0 errors. These are
  partial-run numbers and must not be presented as a completed full-market scan.
- The separate universe counts in that summary are 673 common stocks, 60 rights,
  0 facility rights, 430 fund units, and 2,857 other instruments.
- The candidate CSV contains 20 rows, but every row has
  `volume_audit_status=not_checked` and includes the internal `_indicators`
  DataFrame serialized into the CSV. This is a reporting/data-contract issue:
  remove internal fields from public reports and do not claim volume verification
  until the live audit is actually wired into the main scanner path.
- The artifact's notes describe volume validation and block/cancellation handling
  more strongly than the candidate rows support. Treat those notes as intended
  policy, not proof of implementation.
- Multi-horizon diagnostics CSV contains 320 rows. Partial outputs are useful
  for diagnostics only; not a successful scan result.

### Pattern crash mitigation attempt — current verification pending
- Regression test commit: `edbec7590c22b1e01c55bb8cbc7e3f564a38a3ab`
  (adds nullable/object OHLC coverage to `test_price_action_patterns.py`).
- Code commit: `91d7898df646a6e1a5b396a5640662b34796f848`
  (converts high/low/close cells to Python scalar floats once, then performs
  pivot-window max/min with Python operations; removes repeated pandas
  `to_numeric` and Series `max/min` from the pattern-analysis hot path).
- This is a focused mitigation based on the observed pandas
  `_isna_array` stack, not a confirmed root-cause diagnosis. Do not mark the
  crash fixed until a complete full-market run succeeds.
- Runs triggered by the code commit are in progress at checkpoint time:
  - Full scanner: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46618475126
  - Technical scoring tests: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46618475174
  - Market data tests: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46618475222
- Test workflows for the regression-test-only commit `edbec759` completed
  successfully, but the code-commit test workflows above still need inspection.
- The durable handoff update itself is commit
  `b02e334485376470d55144412d29125b70142c36`; this entry supersedes the
  previous handoff checkpoint after it is committed.

### Immediate next action
Inspect the three runs above to completion. If targeted tests pass but the full
scanner still crashes, capture the new last symbol/stage and continue focused
isolation. Do not make additional broad changes or merge experimental PRs.

### Verification update — 2026-12-01 09:39 UTC
- On code commit `91d7898df646a6e1a5b396a5640662b34796f848`, both test workflows
  completed successfully:
  - Technical Scoring Tests:
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46618475174
  - Test Market Data:
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46618475222
- Full scanner run on the same code commit remains in progress:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46618475126
  Job ID: `142541655498`. The scanner step has started. Its logs were not yet
  retrievable while the job was running; inspect after completion.
- Latest handoff/status commit before this update:
  `dcaacc638affa10781e749510da58ec59096ebd4`.
- Tests passing confirms the unit/regression suites, including the nullable
  OHLC case, but does not prove the full-market native crash is fixed.


## Continuity checkpoint — 2026-12-01 (run 46618475126)

- Full scanner run:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46618475126
  Run ID `46618475126`, job ID `142541655498`, code commit tested:
  `91d7898df646a6e1a5b396a5640662b34796f848`.
- Conclusion: **failure**, exit code 139 (native Segmentation fault).
  TSETMC connection, dependency installation, and artifact upload succeeded.
  The scan reached 161/674 common-stock instruments (last progress
  heartbeat); last instrument logged was `وتوسم`, at
  `indicators_start`. Faulthandler stack ended in NumPy
  `numpy/_core/_methods.py:64 in _any`. The 5-minute faulthandler message is
  diagnostic only; it is not the GitHub job timeout.
- Artifact ID `15471193394`, name
  `tehran-stock-screener-reports`; partial output only, not a successful scan.
- Focused code change committed:
  `abae512c16b88637544a467af42e0d4a4948c88b` —
  `data/indicators.py` now selects the anchored-VWAP 60-session low using
  scalar Python filtering/minimum rather than `Series.notna().any()` and
  `np.nanargmin()`. Both can enter NumPy's array-wide `_any` reduction,
  which matches the native stack and the fact the crash occurred during
  `indicators_start`. This is a strong, testable lead, **not yet a proven
  root cause or confirmed fix**. No analysis feature was removed.
- User priority clarified: block trades and canceled trades are only
  secondary confidence/risk factors. Keep their implementation lightweight;
  do not spend extended time on deep trade-history audits while scanner
  stability and signal/report quality remain unfinished.
- Next: inspect the new commit's technical-scoring and market-data test runs,
  then run the full scanner. If the crash persists, use the new exact
  instrument/stage and stack to isolate the next NumPy/pandas reduction.
  Preserve the 30-minute scanner limit and do not merge experimental PRs.


## Continuity checkpoint — 2026-12-01 (indicator cleanup mitigation, commit 392cb27)

- Default-branch code commit:
  `392cb272d32bbd355009a419efa7b4b6f6213ef3` —
  `Avoid frame-wide pandas replace in indicator cleanup`.
- Re-inspection of failed full scan
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46620248016
  confirms exit code 139 after 576/674 common-stock instruments. The last
  symbol was `دتماد`; the last breadcrumb was `indicators_start`.
  The faulthandler dump points to
  `pandas/core/internals/managers.py:363 in apply`. The indicator function's
  final `data.replace([np.inf, -np.inf], np.nan, inplace=True)` is therefore
  the strongest current suspect because DataFrame-wide replace uses pandas'
  internal manager apply path. This is a strong code-path match, not yet
  conclusive proof of root cause.
- Focused mitigation in `data/indicators.py`: replaced the frame-wide
  DataFrame.replace call with scalar infinity checks per column and writes
  back only columns containing actual infinities. No indicator or scoring
  feature was removed or reweighted.
- On commit `392cb272d32bbd355009a419efa7b4b6f6213ef3`, verified:
  - Indicator Tests run
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46622863930
    — success.
  - Test Market Data run
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46622863865
    — success.
  - Technical Scoring Tests run
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46622863536
    — success, including scanner pipeline, advanced analysis, patterns,
    backtest and chart/report test steps.
  - Full scanner run
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46622863549
    — still in progress at checkpoint time; job ID `142556872231`.
    Setup, dependency installation and TSETMC connection probe succeeded;
    `Run market scanner` remains in progress. Logs/artifact are not yet
    available until the job finishes.
- Do not mark the crash fixed until this full-market run completes and the
  expected stock/fund reports and downstream stages are verified.
- Keep the 30-minute scanner-step limit. Keep block/canceled-trade work
  lightweight and secondary. Do not merge PR #1 or PR #4 without explicit
  approval.

### Next action
Inspect run `46622863549` after completion. If it succeeds, verify all 674
common stocks, only the requested fund groups, report contents, and total
runtime. If it fails, capture the new last symbol/stage and stack before
making another code change.


## Follow-up checkpoint — 2026-12-01 (run 46622863549 failed)

- Full scan on mitigation commit `392cb272d32bbd355009a419efa7b4b6f6213ef3`:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46622863549
  completed with failure. Job `142556872231`, scan step failed with exit
  code 139 (native segmentation fault); TSETMC probe, dependency installation,
  and artifact upload all succeeded.
- The mitigation did change the failure location/progress:
  - The prior run failed after 576/674 at symbol `دتماد`, stage
    `indicators_start`, stack frame pandas `internals/managers.py:363 apply`.
  - This run reached 155/674 before failing, with last symbol `بکاب`,
    last breadcrumb `indicators_start`, and faulthandler's final visible
    native frame in `pandas/core/internals/blocks.py`.
  - The 0:05:00 message is the configured faulthandler periodic traceback
    dump, not the GitHub job timeout. The actual failure is exit 139 at
    approximately 5 minutes, not the 30-minute scanner timeout.
- Important: the frame-wide `DataFrame.replace` operation was removed, but
  the crash persists. This disproves the idea that this one call alone was
  the root cause. The new per-column cleanup performs pandas column
  assignment (`data[column] = values`) only for columns containing
  infinities; that assignment is now a candidate because the latest visible
  frame is in pandas `blocks.py`, but it is not proven. A broader pandas/
  NumPy native instability or another indicator operation remains possible.
- Indicator Tests, Test Market Data and Technical Scoring Tests all passed
  on commit `392cb27`; these unit/integration tests do not reproduce the
  full-market native crash.
- Partial reports artifact:
  `tehran-stock-screener-reports`, artifact ID `15474046297`, expires
  2026-12-15. It contains four files and was uploaded successfully.
- Do not claim the mitigation fixed the crash. Next investigation should
  isolate the failing cleanup/indicator operation with a focused diagnostic
  for symbol `بکاب` and compare against an ordinary healthy symbol, while
  retaining the full indicator set. Avoid random dependency upgrades or
  removing features. Consider a clean process per instrument / process
  isolation if native library state accumulates across hundreds of symbols.
- Keep 30-minute scanner-step limit and do not spend time on block/canceled
  trade detail at the expense of scanner stability.


## Continuity checkpoint — 2026-12-01 (bounded indicator-cache retention)

- Root-cause review of the two exit-139 runs found a significant memory-retention
  design issue in `scanner.py`: every `analyze_symbol` result retained its
  full `_indicators` DataFrame in the global `results` list until all 674
  stocks had been processed. The only later consumers of those frames are
  the initial top-20 volume audit and stock chart generation; the ready-for-
  entry-review list is a filtered subset of the audited top-20. Therefore
  retaining frames for every stock is unnecessary and can cause memory
  growth proportional to the whole market.
- Implemented `_prune_indicator_cache(results, keep=TOP_N)` in
  `scanner.py`. After each completed stock result, it retains frames only
  for the current top 20 by technical score/available points and removes
  frames for non-shortlisted or unscored symbols. This preserves all scores,
  reports, volume audit inputs and chart inputs for the actual candidate
  lists while bounding the cache at 20 frames. Emits
  `INDICATOR_CACHE: retained=... pruned_this_pass=... limit=20`.
- Scanner code commit: `d0cd358375fb77f2be4c6c7d5f5b521c9bc90cd2`.
- Added unit test `test_prune_indicator_cache_retains_only_top_ranked_frames`
  to `test_scanner.py`. The first test run exposed an accounting bug in the
  helper's returned `pruned` count (unscored frames were released but not
  counted); corrected the counter in commit
  `77ee2a76fcfc39141a5963e8036ae6ddec729764`. This does not change pruning
  behavior, only makes the metric accurate.
- Test runs on commit `d0cd358`:
  - Test Market Data run
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46624610534
    — success.
  - Technical Scoring Tests run
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46624610525
    — success, before the new assertion was added.
- Test runs on commit `1a8071b` (includes the new test but before the
  counter correction) failed only at assertion `pruned == 2`; actual
  pruning behavior and retained frame selection passed preceding assertions.
  The counter was corrected in `77ee2a7`; rerun the tests on that commit.
- Full scanner run on `d0cd358`:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46624610801
  — in progress at checkpoint time. Log already shows the cache is capped
  at 20 from stock 29 onward, with pruned frames released as new higher-
  ranked candidates arrive. Do not call it successful until full scan and
  reports finish.
- New full scanner run on `77ee2a7`:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46624761042
  — queued behind the previous scanner run due workflow concurrency.
- Current hypothesis: unbounded retention of hundreds of pandas DataFrames
  is a plausible contributor to the native crash. This is a material
  resource-lifecycle defect, but not proven as the sole root cause until
  the bounded-cache full scan completes. If the crash persists, inspect
  process RSS and native stack, then test clean-process isolation.
- Preserve all technical indicators and the 30-minute scanner-step limit.


### Validation update — commit 77ee2a7

- Corrected the pruning counter so frames discarded for missing/unusable
  scores are included in `pruned_this_pass`. This was a reporting/test
  accounting correction; frame selection behavior is unchanged.
- Technical Scoring Tests:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46624761077
  — success on `77ee2a76fcfc39141a5963e8036ae6ddec729764`, including
  `test_scanner.py` and the new bounded-cache test.
- Test Market Data:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46624761206
  — success on the same commit.
- Full scanner:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46624761042
  — in progress at this update. Job `142563627080`; dependencies and
  TSETMC connection probe passed, market scanner step running. Full job logs
  are not yet available from the GitHub log endpoint while the step runs.
- An earlier full scan on `d0cd358` was canceled when the corrected commit
  was pushed; it is not counted as a failure or a completed validation.
- Next: check run `46624761042` after completion. Verify that
  `INDICATOR_CACHE` stays at 20, that all 674 stocks and the selected fund
  groups complete, that stock/fund reports and chart packs are produced,
  and that the scanner step stays below 30 minutes. Only then conclude
  whether bounded memory retention resolved the native crash.


## TAL market-3 separation — 2026-12-01

- Verified the latest failed full scan run:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46624761042
  Run ID `46624761042`, job `142563627080`, code commit
  `77ee2a76fcfc39141a5963e8036ae6ddec729764`. It failed with exit code 139
  after 250/674 common-stock rows. Last instrument was `کاذر3`, at
  `history_prepare_start`; faulthandler's last Python frame was
  `pandas/core/series.py::_ixs`. The indicator cache stayed bounded at 20.
- User clarified that `کاذر3` is a TAL instrument. Research confirms TAL
  currently uses market-3 instruments; a report on the June 2026 transition
  states that TAL was moved from market 4 to market 3. This is a separate
  trading segment, not a regular continuous-market share. Other symbols with
  the market-3 suffix were also being fed to the ordinary stock scorer.
- Code commit `3489ea404540bda1429f2dfefc7a09c12c1f5d32` adds
  `split_tal_instruments()`: common-stock rows with a trailing market digit
  3 (ASCII/Persian/Arabic) are separated from regular-stock scoring and kept
  as a distinct TAL frame. Universe counts now report total common stocks,
  regular common stocks, and TAL market-3 rows separately. No TAL volume is
  mixed into regular-stock scoring.
- Test commit `49df778a30bf97c29c1a9691fe78074ca5ee4c56` adds regression tests
  for `کاذر3` and `فولاد۳` separation. At checkpoint time the workflows were
  still running:
  - Technical Scoring Tests:
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46626441967
  - Test Market Data:
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46626441870
  - Full scanner triggered by code commit:
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46626433224
  - Earlier duplicate tests on code-only commit:
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46626433008
    and `46626433142`.
- This separation is a classification fix, not proof that the pandas/native
  crash is fixed. Recheck all four runs. If the full scanner passes, verify
  the regular-stock count, TAL count, requested fund groups, artifacts and
  30-minute cap. If it fails, inspect the next exact symbol/stage.
- PR #1 remains open/draft/unmerged; PR #4 remains open/unmerged. Do not merge.


### TAL split validation update

- The final regression-test commit `49df778a30bf97c29c1a9691fe78074ca5ee4c56`
  passed both suites:
  - Technical Scoring Tests:
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46626441967
  - Test Market Data:
    https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46626441870
- The earlier Test Market Data run on code-only commit `3489ea4`
  failed because it ran the pre-update assertion that expected the old
  universe-count schema. The subsequent test commit updated the assertion and
  added explicit ASCII/Persian suffix-3 cases; both final suites passed.
- Full scanner on the TAL-split code commit `3489ea404540bda1429f2dfefc7a09c12c1f5d32`
  is running:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/46626433224
  Job `142569276678`; setup, dependencies and TSETMC probe passed. Scanner
  step is in progress. Logs are not yet available from the GitHub log endpoint.
- Test success verifies the split helper and regression cases only. It does
  not yet verify a full-market run or resolve the prior native crash.


## Follow-up verification — 2026-12-05 (score/backtest audit)

Verified directly against GitHub and the downloaded artifacts:

### Current default-branch state
- Default branch HEAD: `3a554422a172bbbc660127eba7616e2fb3c2e620`
  (`Expand walk-forward research universe`).
- Full scanner workflow run #133:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47528253550
  completed successfully on that SHA.
- Scanner stage: 935 seconds; backtest stage: 869 seconds.
- Backtest processed 90 instruments (75 stock shortlist + 15 funds), 120,843 trades, 7,005 summary rows, and recorded 3 daily-history CDN read timeouts (ومدير، بسويچ، كاوه).
- Twenty final live quotes were valid; 27 stock charts, 15 fund charts, and 20 investor charts were generated; the 20-card Persian PDF passed report validation.
- Artifacts are run-scoped GitHub Actions artifacts, not dependent on ChatGPT conversation memory.

### Backtest findings — interpret as shortlist diagnostics only
- Portfolio backtest (starting capital 3,000,000,000 IRR = 300,000,000 toman):
  - 5 sessions: -2.8505% total return; -29.0252% max drawdown.
  - 10 sessions: +51.2894%; -16.1872% max drawdown.
  - 20 sessions: +48.1221%; -30.1786% max drawdown.
- Same-period benchmark totals: TEDPIX +363.7337%; equal-weighted index +323.9666%.
- The portfolio simulation uses the current scanner shortlist, so current-selection/survivorship bias remains. It also does not model actual price-limit queue priority; staged partial fills are not fully cash-flowed in interim portfolio marks. Do not treat these results as a full-market strategy test.
- Liquidity-adjusted staged-exit means at the configured 100 bps round-trip stress cost:
  - Stocks: 5/10/20 sessions = -0.7057% / -0.2865% / +0.0539%; win rates 37.51% / 37.54% / 36.19%; incomplete-fill observations 57.91% / 54.64% / 50.52%.
  - Funds: 5/10/20 sessions = -0.3051% / +0.2557% / +0.7469%; win rates 37.60% / 39.98% / 40.23%; incomplete-fill observations 55.90% / 55.47% / 53.29%.
- Chronological holdout split: 2026-06-22; training exit embargo was verified in the artifact. Same-date cross-sectional test diagnostics (91 test dates per horizon) were negative:
  - 5 sessions: composite mean daily Spearman -0.0318; technical -0.0409; top-minus-bottom composite quintile spread -0.4009 percentage points.
  - 10 sessions: composite -0.0692; technical -0.0763; spread -0.8055 percentage points.
  - 20 sessions: composite -0.0438; technical -0.0487; spread -0.1315 percentage points.
- The holdout universe is drawn from the current shortlist and is not point-in-time full-market data. These statistics are diagnostic, not probabilities or proof of a universal inverse relationship.

### Experimental remediation PR #74
- Draft PR: https://github.com/smjamasebi-png/tehran-stock-scanner/pull/74
- Branch: `fix/score-governance-backtest`
- Current head at this handoff: `ddb72ff0688ec6008c68d88ab196aeeaba7f91ea`.
- Changes in this PR:
  - Candidate lists use technical score only as a transparent research display sort; composite score values are preserved and not overwritten.
  - Ready-for-entry-review list is fail-closed and remains disabled while score validation is not approved.
  - Holdout diagnostics now calculate same-date cross-sectional correlations, positive-day consistency, and top-vs-bottom score-quintile spread.
  - A score-governance report requires all horizons to pass, a verified exit embargo, and zero backtest data-fetch errors. It does not fit replacement weights, calibrate probabilities, or approve profitability.
  - Daily-history fetch retries one transient connection/read timeout with bounded backoff.
  - PR regression workflow now runs all discovered root and package tests, not only `test_scanner.py tests/`.
- Earlier PR regression run #187 passed 161 tests, but it predates the expanded all-root test command and the final data-error/embargo gate.
- Latest full-suite run #194 was started on the current head and must be checked before this PR is considered ready.
- PR #74 remains draft and unmerged. Do not merge without explicit user approval after all tests and review pass.
- Existing PR #1 remains open and unmerged; do not change its state. Other pre-existing open PRs are not part of this remediation.

### Next actions
1. Inspect PR #74 run #194 and fix any failures.
2. Confirm all root and package tests pass on the final PR head.
3. Keep PR #74 draft until user approval; do not push experimental changes directly to `main`.
4. After approval/merge, run the full scanner and backtest again. Verify whether the new bounded daily-history retry recovers the three previous CDN timeouts, then inspect the newly generated `composite_score_governance.json`.
5. Do not enable entry review or treat scores as actionable until the new independent evidence supports them. A ranking-gate pass alone does not establish strategy profitability.


### Final PR #74 handoff update — 2026-12-05 18:59 UTC
- Latest PR head: use the live head SHA shown on PR #74; this handoff note intentionally does not pin a commit hash.
- Latest PR regression workflow run #209 passed:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47556994669
  Result: **283 passed in 12.78 seconds**; Python compile step also passed.
- CI uses `pytest --import-mode=importlib --ignore=test_data.py`: importlib mode resolves duplicate root/package test basenames; `test_data.py` is excluded because it is a legacy manual inspection script containing live CDN calls. The deterministic `test_market_data_unit.py` tests, including the new daily-history timeout retry, are included.
- Additional guardrail: investor Markdown, PDF and trade-plan CSV now explicitly mark entry review disabled. PDF displays this status at report level and on each card.
- Legacy test expectations were corrected where they contradicted actual implementation (monthly history length, sector advancer count, entry-date matching for ADV, and technical research ranking). No production market-regime or execution logic was changed for those test-only corrections.
- Current PR #74 remains **open, draft, mergeable, and unmerged**. Main remains at `3a554422a172bbbc660127eba7616e2fb3c2e620`; no experimental remediation was pushed directly to main.
- Do not merge until the user explicitly approves. After approval and merge, the next operational task is a full scanner/backtest run to verify the daily-history retry and inspect `reports/composite_score_governance.json`. The current PR regression pass is not a substitute for that live-data run.
- Even if research-ranking governance later passes, entry review remains manually disabled; a ranking association test does not prove a profitable strategy. Full-market point-in-time testing, broader historical cancellation reconciliation, and price-limit queue simulation remain open requirements.


## Continuity checkpoint — 2026-12-05 (run 134; scan succeeded, backtest pending)

### Verified repository and merge state
- PR #74, "Gate candidate promotion on chronological score validation", was
  squash-merged into `main`.
- Merge commit: `f4605e10e76f70ce037bf751e5496b5f576075ef`.
- The merge triggered full workflow run #134:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47559731132

### Full scanner run 134 — scan job succeeded
- Run ID: `47559731132`; scan job ID: `145797988675`.
- Commit tested: `f4605e10e76f70ce037bf751e5496b5f576075ef`.
- Scan job conclusion: **success**. Scanner stage duration: 1,059 seconds.
- TSETMC connection probe returned HTTP 403 (1,275 bytes). The scanner
  nevertheless completed using its configured data paths; do not describe the
  probe itself as successful.
- Scanner summary: 367 regular common-stock instruments; 362 scored; 234
  strong; 115 watch; 5 insufficient-history; 0 scanner errors.
- Instrument classification audit: 654 common-stock-related instruments
  classified as 367 regular, 286 special-market variants (281 compensation
  variants and 5 odd-lot variants), and 1 confirmed TAL. No unresolved
  suffix-3/special variants. Special variants are classified separately,
  not mixed into regular-stock ranking.
- Rights universe: 59 instruments; 0 scored because all 59 had insufficient
  history. Rights remain diagnostic-only and execution-blocked.
- Funds: 15 scanned and scored; 13 strong, 2 watch; 0 errors. All 15 fund
  charts generated.
- Top-20 stock charts: 20 expected, 20 validated.
- Critical report validation: PASS; 20 candidate records; Persian investor
  PDF and archive published.
- Scanner artifact: `tehran-stock-screener-reports`, ID
  `15949809694`, size 30,498,994 bytes, expires 2027-03-05.
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47559731132/artifacts/15949809694
- Immutable release:
  https://github.com/smjamasebi-png/tehran-stock-scanner/releases/tag/scan-134-47559731132

### Output governance and data limitations
- `score_governance.status=not_approved_for_entry_review`;
  `entry_review_enabled=false`. Ready-for-entry-review list is empty (0).
  Watchlist contains 5 and no-entry list contains 10. Preserve the fail-closed
  gate; do not turn the technical ranks into buy signals.
- Top-20 live-quote check: 20/20 status-valid, but all 20 were
  `daily_history_session`; **0 were current-session intraday quotes**.
  Thus these are validated latest daily-history snapshots, not live intraday
  prices.
- The initial TSETMC market-watch probe's HTTP 403 remains a connectivity
  concern and requires investigation even though the scan succeeded.
- Top-20 CSV audit: 19 volume audits verified, 1 unverified; block-trade
  status was `not_assessed` for all 20. Corporate-action adjustments remain
  unverified and fundamentals/Codal remain unavailable.
- The report states trade-row reconciliation is limited to the expanded
  shortlist; it must not be interpreted as whole-market cancellation
  verification. No inference about canceled trades outside audited symbols.
- Signal-quality values (including `high_heuristic`) are heuristic strength/
  coverage/confluence metrics, not probabilities of profit.
- The generated investor report explicitly lists corporate-action,
  fundamentals, trade-row scope, block-trade, and execution limitations.

### Backtest status at checkpoint
- Backtest job ID: `145803457361`.
- Setup, checkout, dependency installation, and download of scanner reports
  completed successfully.
- Walk-forward backtest step was still `in_progress` at last verification;
  no conclusion or backtest artifact was available yet.
- Do not report run #134 as fully complete until the backtest job and overall
  workflow reach a terminal conclusion and its reports are inspected.

### Next actions
1. Poll run #134 until the backtest job completes or reaches its 60-minute
   timeout; inspect logs, metrics, and backtest artifact.
2. Investigate why the market-watch probe returns HTTP 403 and add a reliable
   observable fallback/status path without masking source failure.
3. Preserve intraday-vs-daily quote distinction in all user-facing reports.
4. Keep entry-review disabled until a genuinely independent chronological
   score validation passes.
5. Update this checkpoint with final backtest conclusion and artifact IDs.



## Continuity checkpoint — 2026-12-05 20:06 UTC (PR #75 merged)

### TSETMC health-probe correction
- PR #75, "Validate both TSETMC market-watch CDNs in health probe":
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/75
- Squash-merged successfully into `main`.
- Merge commit: `eafd90fc13695fa9b5dea45769fc37eeb2f57b76`.
- Changed only `.github/workflows/main.yml` preflight step. It independently
  probes `cdn.tsetmc.com` and `cdn10.tsetmc.com`, validates HTTP response,
  JSON object shape, and a non-empty `marketwatch` list, and prints
  per-source diagnostics plus PASS/DEGRADED. A degraded probe remains
  fail-soft and does not prevent the scanner's internal endpoint fallback.
- Confirmed the production parser in `data/market_data.py` reads the same
  `marketwatch` key and already tries primary then mirror.
- PR regression run #214:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47562624024
  completed successfully. Job `deterministic-tests`: compile step passed and
  complete deterministic test suite passed. No live CDN validation was part
  of this regression run; actual primary/mirror availability remains to be
  observed in the next full scanner workflow.
- No push-triggered workflow run was returned for the merge SHA at the time
  of this checkpoint. Do not claim a post-merge full scan has run.

### Run #134 follow-up
- Re-polled run #134:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47559731132
- Scan job remains completed successfully; backtest job
  `145803457361` is still reported `in_progress`, with the walk-forward
  step running and artifact-upload step pending.
- Attempt to retrieve the live backtest job log returned a storage
  BlobNotFound error. No backtest conclusion or new backtest artifact can be
  recorded yet. Poll again; if the job reaches timeout/failure, use the job
  conclusion and available run artifacts/log endpoints before changing code.

### Current governance and next actions
1. Keep `entry_review_enabled=false`; the run #134 score governance was not
   approved and ranks remain research-only.
2. Poll run #134 until the backtest job reaches a terminal state; inspect
   available reports before interpreting its metrics.
3. On the next full scan, verify the new per-CDN health-probe lines. Do not
   assume either CDN is available until the workflow prints its measured
   status and row count.
4. Continue improving quote freshness/source provenance, cancellation and
   block-trade reconciliation, and realistic fill/queue backtesting. These
   remain unresolved quality gates, not completed features.



### Follow-up verification — 2026-12-05 20:10 UTC

- Main HEAD is `41b24fdd85842cd2d629a46a8b696ca18c74109b`.
- PR regression run #216 on that HEAD completed successfully:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47563362148
  Job `deterministic-tests`: compile and full deterministic test steps passed.
- The merge of PR #75 triggered the new full scanner run #135:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47563322704
  It is currently `pending` behind the existing full scanner run because the
  workflow concurrency group intentionally serializes scans. No run #135 jobs
  have started yet. Its successful creation confirms GitHub accepted the
  updated workflow definition, but does not validate live CDN responses.
- Run #134 remains `in_progress`; scan job is successful and backtest job
  `145803457361` remains in its 50-minute backtest step. Its log-download
  endpoint currently returns BlobNotFound, so no final backtest metrics or
  conclusion are available. Workflow-level backtest job timeout is 60 minutes.
- The next operational check is to poll #134 and #135. After #135 starts,
  inspect the two `TSETMC_PROBE source=...` lines and verify which endpoint(s)
  returned a non-empty, valid MarketWatch. Preserve the fail-soft behavior.



## Continuity checkpoint — 2026-12-05 20:13 UTC (run 134 backtest completed)

### Verified main and workflow state
- Default branch HEAD before this documentation update:
  `6bf2b01f048304fd4c06920e6369f201f15395cc`.
- Full scanner workflow run #134:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47559731132
  completed successfully, including both scan and backtest jobs.
- Backtest job `145803457361` completed successfully. Stage duration:
  1,501 seconds (about 25 minutes).
- Backtest artifact `tehran-stock-backtest-reports`, ID
  `15950912641`, size 51,449,694 bytes, expires 2026-12-19:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47559731132/artifacts/15950912641
  (GitHub Actions run artifact; use run #134 artifact page if direct link changes.)
- Artifact was downloaded and inspected. It contains 120 files, including
  baseline, staged-exit, liquidity/cost sensitivity, portfolio, temporal
  validation, and score-governance reports.

### Backtest #134 — exact verified results
- 90 current-snapshot shortlist instruments processed (75 stocks + 15 funds),
  127,274 trade rows, 7,111 summary rows, zero fetch/data errors.
- Score governance remains `not_approved`; `entry_review_enabled=false`;
  probability calibration was not performed.
- Chronological holdout has 6,132 observations and 91 cross-sectional dates
  per horizon. It failed all three horizons:
  - 5 sessions: composite Spearman -0.0326; positive-day fraction 43.96%;
    technical Spearman -0.0369; positive-day fraction 40.66%;
    top-minus-bottom score-quintile spread -0.7599 percentage points.
  - 10 sessions: composite Spearman -0.0409; positive-day fraction 37.36%;
    technical Spearman -0.0432; positive-day fraction 39.56%;
    spread -1.1668 percentage points.
  - 20 sessions: composite Spearman -0.0015; positive-day fraction 49.45%;
    technical Spearman +0.0035; positive-day fraction 47.25%;
    spread +0.3936 percentage points.
- The 20-session positive spread alone is insufficient: mean rank association
  is near zero and positive-day consistency is below threshold. Do not fit
  weights to this same holdout or claim an inverse strategy.
- Liquidity-adjusted staged-exit mean net returns at 100 bps:
  - Stocks, 5/10/20 sessions: -0.5845% / -0.0655% / +0.2065%;
    win rates 40.01% / 40.05% / 38.13%.
  - Funds: -0.2975% / +0.2580% / +0.7676%;
    win rates 37.87% / 39.94% / 40.31%.
  - Mean fill ratios were roughly 69%-79%; incomplete-fill observations
    remained about 50%-57%. Daily OHLCV cannot model actual price-limit queue
    priority or order-book fills.
- Long-only portfolio simulation (starting 3 billion IRR / 300 million toman):
  - 5 sessions: +35.9574% total return, max drawdown -28.7431%.
  - 10 sessions: +26.9836%, max drawdown -29.0701%.
  - 20 sessions: +33.9822%, max drawdown -28.8896%.
  - Same-period benchmarks: TEDPIX +372.9539%; equal-weighted +332.6722%.
  - The simulation materially underperformed both benchmarks. It is
    current-shortlist-biased, has high turnover, and its own report notes
    partial staged fills are not separately cash-flowed in interim marks.
    Treat it as a research diagnostic, not deployable portfolio evidence.
- The configured cost sensitivity shows stock liquidity-adjusted mean net
  returns become negative at 150 bps for all horizons; at 200 bps all
  stock/fund horizons are negative. These are modeled costs, not verified
  broker fee schedules.
- These results are not a point-in-time full-market test. Historical
  cancellation reconciliation, block-trade treatment, corporate-action
  certification, and order-book queue simulation remain limitations.

### TSETMC probe run #135
- PR #75 merge triggered run #135:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47563322704
- It has now started; scan job `145811268283` passed setup and dependency
  installation, completed the new dual-CDN probe, and is running the scanner.
- The live job-log download endpoint returned BlobNotFound during this check,
  so the actual per-CDN status/row-count lines are not yet available. Do not
  claim either CDN passed until those lines or the resulting logs can be read.

### Next actions
1. Poll run #135 after completion; inspect the health-probe lines, scanner
   outputs, and artifacts. Record primary/mirror status independently.
2. Keep score governance fail-closed. Do not tune weights on the failed
   holdout; reserve a later chronological period or a point-in-time universe
   for any new validation.
3. Investigate portfolio benchmark underperformance and correct the simulation
   accounting before interpreting portfolio returns: partial staged exits need
   actual dated cash flows, realistic cash/exposure accounting, and benchmark
   comparability. Preserve existing baseline outputs for reproducibility.
4. Prioritize a point-in-time universe and historical trade-status/cancellation
   data audit before describing results as market-wide.
5. Update this status file with run #135's final verified outcome.


## Continuity checkpoint — 2026-12-08 14:25 UTC (PR #76 merged; run #139 underway)

### Current main revision and verified code changes
- Main HEAD at this checkpoint: `476b738290f8b27e8fc723c1dcc10d71cd0aec16`.
- PR #76, "Replay dated liquidity-capped staged exits in portfolio cash flows", is merged:
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/76
- The execution audit now records absolute daily share capacity for every staged fill in addition to date, type, price, planned weight and reference-size fill weight.
- The portfolio simulator replays actual staged sale proceeds on their actual dates. Multiple stages for one symbol/session share one capacity budget; fill capacity is applied to the portfolio's actual sized share count.
- The modeled round-trip cost is reserved once at entry. Unfilled residual shares are released at entry price on terminal exit, receiving zero credited P&L, preserving the previous conservative convention.
- Legacy aggregate-return accounting remains as a fallback for records without the complete staged-fill capacity contract.
- Important modeling limitation: the full modeled round-trip cost is reserved at entry as a timing approximation. This is not a broker-specific fee schedule. No order-book queue priority, price-limit queue, cancellations or broker-level partial fills are simulated.

### Verification after PR #76
- PR regression run #225:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/48080565997
  completed successfully. `compileall` passed and the full deterministic suite reported **286 passed in 20.27s**.
- Main push regression run #226:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/48080846709
  completed successfully. `compileall` passed and the full deterministic suite reported **286 passed in 11.64s**.
- PR #76 was not merged until the PR regression suite passed. The first integration run #223 had five failures; those were corrected, and runs #224 and #225 passed.

### Run #135 — dual-CDN probe and backtest
- Run #135:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/47563322704
  completed successfully for both scan and backtest jobs.
- The new health probe returned:
  - Primary `https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch`: HTTP 200, 2,659,000 bytes, 3,947 MarketWatch rows, valid.
  - Mirror `https://cdn10.tsetmc.com/api/ClosingPrice/GetMarketWatch`: DNS resolution failure; invalid/unavailable in this run.
  - Overall probe result was PASS because the primary source was valid. Do not describe the mirror as verified.
- Backtest processed 90 shortlist instruments, 127,274 trade rows and 7,111 summary rows, with zero data errors.
- Score governance remained `not_approved`, `entry_review_enabled=false`, and probability calibration `not_performed`.
- Chronological holdout remained failed at all horizons:
  - 5 sessions: composite Spearman -0.0326; positive-day fraction 43.96%; technical Spearman -0.0369; technical positive-day fraction 40.66%; top-minus-bottom score-quintile spread -0.7599 pp.
  - 10 sessions: composite Spearman -0.0409; positive-day fraction 37.36%; technical Spearman -0.0432; technical positive-day fraction 39.56%; spread -1.1668 pp.
  - 20 sessions: composite Spearman -0.0015; positive-day fraction 49.45%; technical Spearman +0.0035; technical positive-day fraction 47.25%; spread +0.3936 pp.
- These results are from the pre-PR #76 portfolio engine. Do not treat them as the new staged-cash-flow replay results.
- Run #135 backtest artifact ID `15952491991`, name `tehran-stock-backtest-reports`, expires 2026-12-19. Scan artifact ID `15951611664`, name `tehran-stock-screener-reports`, expires 2027-03-05.

### Current full end-to-end validation — run #139
- Merge of PR #76 triggered main full workflow run #139:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/48080846657
- It is running on main SHA `476b738290f8b27e8fc723c1dcc10d71cd0aec16`.
- At this checkpoint, scan job `147528156690` has completed setup, dependency installation and the dual-CDN probe; the full scanner step is still running. The backtest job has not yet been reported as started.
- The probe step's green conclusion is fail-soft; it does not by itself prove both CDNs were valid. Inspect the individual primary/mirror lines after logs are available.
- Next: poll run #139 through scanner completion, report validation, and backtest completion. Inspect the new portfolio summary/equity curve/trade artifacts, especially cash flows, unfilled residuals, drawdown and benchmark alignment.

### Governance and remaining work
- Keep the score gate fail-closed. Do not promote candidates to entry review or claim a success probability above 80%; probability calibration has not been performed.
- Do not tune scoring weights against the failed holdout. Use a later untouched chronological period or a point-in-time full-market universe for new validation.
- The new cash-flow accounting is technically tested, but its full historical output remains pending until run #139's backtest completes.
- Historical transaction cancellation reconciliation, block-trade treatment, corporate-action certification, point-in-time universe construction and order-book queue simulation remain limitations.
- Keep the repository public/free and preserve scheduled plus manual execution. Do not introduce paid APIs or services.


## Continuity checkpoint — 2026-12-08 16:40 UTC (run #144 completed; PR #82 merged)

### Run #144 — full scanner and 150-stock/15-fund backtest
- Workflow run #144 completed successfully on main revision `25f517d65b0c23ead460c1ae19611428b65c646c`:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/48094247510
- Scan job `147582274307` and backtest job `147600198491` both completed successfully. The backtest report artifact is ID `16188791670`, name `tehran-stock-backtest-reports`, 74,577,157 bytes, expires 2026-12-22. Scan artifact ID `16187040657`, 30,219,400 bytes, expires 2027-03-08.
- Backtest generated at `2026-12-08T16:32:26Z`: 165 instruments (150 stocks + 15 funds), 233,001 trade rows, 13,359 summary rows, zero instrument-level errors, 1,739.58 seconds elapsed. All 165 instrument audits completed.
- Lookback 500 sessions; next-session open entry; 5/10/20-session horizons; 100 bps assumed round-trip cost. The stock/fund selection is from the current research candidate lists, not a point-in-time full-market universe. Corporate-action adjustments remain source-unverified; block trades and actual queue priority are not modeled.
- Main scan results: 366 regular common stocks, 361 scored; 271 strong, 81 watch, 5 insufficient history; 0 scan errors. Top-20 quote audit: 18 valid current-session intraday, 2 unavailable (میدکو and سهرمز); no stale/date mismatch among validated quotes. Top-20 latest volume audit 19/20 verified; one unverified (غزر). Historical volume audit across two prior sessions 19 verified, one partial. These are run-date-specific, not current prices.
- The primary MarketWatch CDN passed its health check; the mirror DNS failure remains unresolved. Do not describe the mirror as available.
- Metadata diagnosis confirmed that current MarketWatch does not provide usable group codes for these suffix-3 rows: 262 exact InstrumentInfo requests were attempted; 261 exact instrument-code matches recovered F3/G3 codes (140 F3, 121 G3), one read timeout remained for وساخت3. The report CSVs reconcile: 261 unique compensation rows with valid exact IDs/codes; the special-variants CSV has 264 rows including 2 odd-lot variants and 1 suffix-3 subtype-unverified row. The 261-row mapping is suitable as a candidate seed only after a versioned exact-ID cache with TTL and strict code validation is implemented; do not cache وساخت3 or infer by symbol alone.
- Data quality across 165 instruments: 81,233 raw daily rows; 14,338 rows excluded for missing/nonpositive OHLC (14,301 zero-volume/non-trading rows); no high-below-low rows. Corporate-action feed/adjustment audit counted 2,845 events (2,374 price adjustments, 385 share changes, 14 inferred reference breaks); all remain retrospectively unverified.
  
### Run #144 score governance — still failed closed
- `composite_score_governance.json`: `not_approved`; `entry_review_enabled=false`; probability calibration `not_performed`; strategy profitability approval false. Holdout embargo verified and backtest data error count zero.
- Holdout: 12,470 observations, 147 symbols, 92 cross-sectional dates at each horizon.
  - 5 sessions: composite Spearman -0.0431, positive-date fraction 41.30%; technical Spearman -0.0461, positive-date fraction 41.30%; top-minus-bottom composite quintile spread -0.6423 percentage points.
  - 10 sessions: composite -0.0813, positive-date fraction 25.00%; technical -0.0826, positive-date fraction 27.17%; spread -1.5707 pp.
  - 20 sessions: composite -0.0668, positive-date fraction 39.13%; technical -0.0561, positive-date fraction 38.04%; spread -1.5859 pp.
- All three horizons failed every directional score-governance check. Do not tune weights on this holdout, promote candidates to entry review, or express score as win probability.
- Pooled descriptive buckets also do not show monotonicity: at 5 sessions the 80–100 score bucket win rate was 49.83% vs 52.78% for 60–69.9; at 20 sessions 59.78% vs 63.56%. These are descriptive pooled outcomes, not calibrated probabilities.

### Run #144 portfolio and execution diagnostics
- Starting capital 3,000,000,000 IRR (300,000,000 toman); five maximum simultaneous positions, 20% max position, 1% risk budget per trade, 40% sector cap. Dated staged cash flows were replayed when absolute daily share-capacity data existed; round-trip costs reserved at entry; unfilled residual receives entry principal only at terminal exit.
- Portfolio results:
  - 5 sessions: final marked equity 4.063B IRR (406.27M toman), return +35.4245%, max drawdown -21.5289%, 516 closed positions, win rate 48.84%, profit factor 1.2319.
  - 10 sessions: 4.004B IRR (400.44M toman), +33.4804%, max drawdown -20.5688%, 280 closed, win 43.21%, profit factor 1.3048.
  - 20 sessions: 4.147B IRR (414.69M toman), +38.2314%, max drawdown -12.3524%, 166 closed, win 42.17%, profit factor 1.5184.
- The same-period benchmark rows show TEDPIX +368.6549% and equal-weighted +335.7558%; the modeled portfolio materially underperformed both. High turnover was 13,668.9%, 6,973.3%, and 4,266.0% of average equity for 5/10/20 horizons. These figures are research diagnostics, not expected future returns.
- Liquidity-adjusted staged exits at 100 bps: stocks mean net return -0.5707/-0.0476/+0.2013% for 5/10/20 sessions; funds -0.2596/+0.3234/+0.8189%. Mean fill ratios ~72.77–78.79% for stocks and ~68.77–73.24% for funds; incomplete fills ~49–56%. At 150 bps, stock results are negative at all horizons; at 200 bps, stock and fund results are negative at all horizons.
- Limitations remain: no order-book queue/price-limit priority, no broker-level execution, historical trade cancellations are not reconciled for the full universe, block trades are not incorporated, and corporate-action source validity is not certified. Portfolio results should not be used as evidence of strategy profitability because of current-shortlist bias and severe benchmark underperformance.

### PR #82 merged — bounded InstrumentInfo read-timeout retry
- PR #82, “Retry transient TSETMC InstrumentInfo read timeouts”, merged after run #144 completed:
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/82
- Merge commit: `faf999ecb2b45a2f27ccf2b53921b7ee4d2cedd7`.
- PR regression workflow run ID `48103217055` completed successfully: compile passed and 292 deterministic tests passed. The change retries exactly once for a wrapped/read-timeout signature, waits one second, and does not retry DNS/other connection errors. No score weights or entry gates changed.
- A fresh main-branch regression/full workflow after the merge still needs verification.

### Corrected PR #81 diagnosis and next work
- PR #81's skip-existing-metadata logic does not reduce requests in this live payload: `marketwatch_codes_sufficient=0`, `skipped_existing_metadata=0`; F3/G3 codes come from InstrumentInfo enrichment, not raw MarketWatch. Preserve this diagnosis and avoid claiming PR #81 solved the metadata-call cost.
- Next priorities:
  1. Verify the post-PR #82 main workflow and quote-audit recovery for transient InstrumentInfo timeouts.
  2. Implement an exact-insCode versioned cache for F3/G3 metadata (7-day TTL candidate), with source timestamp, schema/code validation, exact-ID-only matching, stale/malformed fallback to live lookup, fail-closed unresolved classification, and audit counters/tests. Seed only the 261 reconciled exact-ID mappings; never infer from symbol alone.
  3. Investigate portfolio benchmark underperformance and high turnover; retain current score gate disabled.
  4. Improve point-in-time universe and historical cancellation/block-trade/corporate-action verification before any profitability claims.
  5. Keep scheduled and manual execution, public/free repository, and no paid data dependencies.


### Post-PR #82 integration check — 2026-12-08 16:36 UTC
- Merge commit `faf999ecb2b45a2f27ccf2b53921b7ee4d2cedd7` triggered PR Regression Tests run #240 (`48107546515`), which completed successfully; compile and full deterministic test steps passed.
- The full main workflow run #145 (`48107546520`) is underway on the merge commit. At the latest check, the dual-CDN probe completed and the full market scan step was running. Wait for its report artifact before assessing whether the one-time InstrumentInfo read-timeout retry improves quote coverage.


## Continuity checkpoint — 2026-12-08 17:35 UTC (PR #83/#84 merged; runs #146/#147 queued)

### Verified main branch and pull requests
- Main HEAD: `765c7315a10a36cbac818a2db4dd6ab5faeb5c47`.
- PR #83, "Persist verified market-variant metadata by exact TSETMC instrument code", is closed and merged. Merge commit: `217ee8c82465cd4a90c56d0d9dccea075acae5c1`.
- PR #84, "Use current-session TSETMC trades for same-day volume reconciliation", is closed and merged. Merge commit: `765c7315a10a36cbac818a2db4dd6ab5faeb5c47`.
- PR #84 regression run #251 (`48118077551`) completed successfully. Main regression run #252 (`48118305279`) also completed successfully on the merged commit. These are deterministic regression checks, not proof that the live GetTrade endpoint has returned valid current-session rows in a full scan.
- Keep the repository public/free, preserve manual and scheduled runs, and do not add paid dependencies.

### PR #83 — persistent exact-insCode market-variant cache
- Cache implementation is in `data/market3_metadata.py`; scanner uses `reports/market3_metadata_cache.json`.
- Records are keyed by exact TSETMC `insCode`, validate the embedded returned ID, require usable F3/G3 classification fields, and use a 14-day TTL.
- GitHub Actions `.github/workflows/main.yml` restores the most recent cache using the `market3-metadata-v1-` prefix and saves each run under a unique run-ID key. This avoids overwriting immutable cache keys and lets later scheduled/manual runs restore the latest snapshot.
- Run #146 (`48116219635`) started on the PR #83 merge commit. Its cache-restore step completed successfully; its scanner step was still reported in progress at the last check. No run artifact was listed yet. The workflow job log endpoint returned BlobNotFound, so cache hit counts, cache record count, cache save, and end-to-end scan completion are not yet verified.
- Run #147 (`48118305270`) was created on the PR #84 merge commit and was pending behind the active full scan because the workflow concurrency group intentionally serializes full scans. No jobs had started at the last check.
- Do not claim the cache is operationally proven until a completed run reports cache restore/hit/save counters and a subsequent run demonstrates reuse.

### PR #84 — same-day transaction detail route
- Adds `get_current_trade_history(ins_code)` using `Trade/GetTrade/{insCode}`.
- `get_latest_trade_rows` tries this route only when the latest daily-bar date equals the current Tehran calendar date. It accepts rows only when every row has a parseable exact `dEven` matching that date; returned `insCode`, when present, must match the requested ID. Empty, stale, date-unverifiable, or failed current-route responses fall back to dated `GetTradeHistory`.
- The audit records the selected source and any fallback reason. Existing cancellation, unknown-status, duplicate, and daily-volume reconciliation rules remain in place.
- Tests cover endpoint payload/identity, current-session routing, date-mismatch fallback, and prior-session historical routing. PR and main regression workflows passed.
- Important: mocked/deterministic tests do not prove the live TSETMC route works or that its `dEven`/identity fields are present for all real symbols. Run #147 is the first full scan on this code; inspect its live volume-audit outputs before declaring the 16/20 issue resolved.

### Run #145 — completed full scan and backtest (pre-PR #83/#84)
- Full workflow run #145 (`48107546520`) completed successfully on SHA `faf999ecb2b45a2f27ccf2b53921b7ee4d2cedd7`; both scan and backtest jobs succeeded.
- Scan artifact `tehran-stock-screener-reports`, ID `16188403973`, size 30,400,204 bytes. Backtest artifact `tehran-stock-backtest-reports`, ID `16193935249`, size 74,973,690 bytes; both were unexpired at the checkpoint.
- Backtest audit: 165 instruments (150 stocks + 15 funds), 234,021 trade rows, 13,359 summary rows, zero instrument-level errors; 500-session lookback; next-session-open entries; 5/10/20-session horizons; assumed 100 bps round-trip cost.
- Score governance remained `not_approved`, `entry_review_enabled=false`, probability calibration `not_performed`, and strategy profitability approval false. Holdout embargo was verified and data error count was zero, but all 5/10/20-session directional ranking checks failed. Keep the entry gate closed; do not tune weights on this same holdout.
- Scan report: 366 regular common stocks, 361 scored, 0 scan errors; 15 requested funds matched the fixed exact-ID list (8 equity, 5 leveraged, 2 saffron). The top-20 live quote audit was 20/20 valid (4 current-session intraday, 16 daily-history-session).
- Market-variant enrichment in this pre-cache run attempted 262 exact InstrumentInfo lookups and recovered 262 exact ID/code matches; classification titles were unavailable for all 262. This validates exact ID/code retrieval for that run, not persistent cache reuse.
- The 264 special variants were classified as 262 compensation-market variants and 2 odd-lot variants; no block-trade variants were identified in that MarketWatch snapshot. This does not establish that block trades never occur.
- Backtest artifact was downloaded and inspected. It contains the full audit, trade/summary CSVs, score governance, and portfolio reports. Treat its 234,021 rows as current-shortlist research, not point-in-time full-market evidence. Historical cancellation coverage, block-trade separation, corporate-action certification, and order-book queue simulation remain limitations.

### Current next actions — do not skip
1. Poll full scanner run #146 (`48116219635`) to terminal state. If it exceeds the 30-minute scanner step timeout or 40-minute job timeout, inspect the final step/log and preserve the failure evidence; do not cancel it merely to start #147.
2. Once #146 completes, inspect its artifact and cache telemetry: cache restored, cache records/hits, exact-ID validation, live lookup count, unresolved rows, cache save. Then allow #147 to start.
3. In run #147, specifically verify real `GetTrade` route usage, per-symbol source/fallback reason, exact `dEven`, row status completeness, canceled/unknown counts, and reconciliation to daily reference volume. Compare the same 20-symbol cohort against run #145/146. Never infer cancellation from a volume mismatch.
4. If the current route fails live, retain the safe dated-history fallback and mark those audits unverified; investigate official response shape/route before another code change.
5. Continue the 33-case historical trade audit and separate block trades. Preserve raw payload fixtures and conflicting `nTran` groups; do not deduplicate conflicting rows without evidence.
6. Continue point-in-time universe and corporate-action source validation. Preserve the score gate as fail-closed because the current walk-forward ranking is not predictive.
7. Update this file after each verified run/PR with exact SHA, run IDs, artifact IDs/expiry, results, limitations, and the next action. This file is the canonical cross-chat project handoff; do not rely solely on chat history.


### Additional source-code audit — transaction collision policy (2026-12-08 17:36 UTC)
- Inspected `data/trade_data.py` and the live latest-session gate in `scanner.py`.
- `audit_trade_history` conservatively marks `volume_complete=false` whenever the same `nTran` has differing source payloads; it retains conflicting rows rather than deduplicating them. Exact full-row duplicates are excluded after the first copy. Missing/unrecognized cancellation flags remain `unknown`, not valid.
- The latest-session scanner gate currently uses a narrower `row_statuses_complete` check (zero unknown-status rows and zero invalid-volume rows) plus exact reconciliation to the daily volume. It intentionally allows a collision group to be considered resolved for the *aggregate volume gate* when the retained valid-row sum matches the official daily volume, while recording `ntran_collisions_resolved_by_daily_volume`.
- This is not equivalent to resolving the row-level identity conflict. A matching aggregate can be coincidental; the collision remains a manual/forensic ambiguity. Do not silently call the row-level audit complete. Review whether the investor-facing signal gate should remain permissive in this case, or whether collisions should force `unverified` until a documented TSETMC transaction-ID semantic or independent count/reference resolves them. Add a regression test for the chosen policy before changing it.
- Run #145 backtest's `backtest_audit.json` explicitly warns that its historical daily OHLCV rows do not independently prove cancellation removal, and block trades are not merged. It is not a substitute for the live transaction-detail audit.


### Run #146 scan-stage result — first cache population (2026-12-08 17:36 UTC)
- Run #146 (`48116219635`) scan job `147654607083` completed successfully on PR #83 merge SHA `217ee8c82465cd4a90c56d0d9dccea075acae5c1`. Scanner elapsed time: 1,044.6 seconds (17m 24.6s). The full workflow is not yet complete: the dependent backtest job `147667928265` is still running.
- Scan artifact `tehran-stock-screener-reports`, ID `16193563983`, size 30,212,439 bytes, was downloaded and inspected.
- Exact cache audit from `market3_metadata_enrichment_audit.json`: `cache_records_loaded=0`, `cache_hits=0`, `cache_misses=262`, `cache_expired_records=0`, `cache_records_saved=262`, `cache_ttl_days=14`; all 262 live requests returned exact instrument-code matches and usable F3/G3 codes. The cache JSON contains 262 records, schema version 1, keyed by exact `insCode`. This is a verified first population, not yet proof of cache reuse. Run #147 must show hits and reduced live lookup attempts.
- Scan counts: 366 regular common stocks, 361 scored, 278 strong, 70 watch, 5 insufficient history, 0 scan errors. The fixed 15-fund universe returned 15 scored funds (13 strong, 1 watch, 0 insufficient, 0 errors).
- Top-20 quote audit: 20/20 valid, but all 20 used `daily_history_session`; none were current-session intraday. Treat as valid same-session daily-history quote references, not intraday/live streaming quotes.
- Top-20 latest volume audit remained unverified for all 20; `volume_rule_included=false` for all 20. Prior-session historical audit was verified for most but partial/not-requested for some. This run predates PR #84 and therefore does not test the new `GetTrade` route.
- MarketWatch snapshot classification: 366 regular stocks, 262 compensation variants, 2 odd-lot variants, 0 block variants observed in this snapshot. No inference that block trades do not exist.
- Run #146 cache artifact demonstrates the cache file was saved in the scan reports. The Actions cache-save step also completed successfully; next run must prove restore from this saved cache.

### Immediate run state after #146 scan stage
- Run #146 backtest job `147667928265` is still running; wait for its conclusion and artifact before recording end-to-end success.
- Run #147 (`48118305270`) remains pending on main SHA `765c7315a10a36cbac818a2db4dd6ab5faeb5c47` (PR #84 code). It should begin after run #146 completes because full scans are serialized.
- Do not interpret the successful #146 scan as verification of PR #84; its source SHA predates that merge.


### Preservation check — legacy experimental pull requests
- Rechecked PR #1: still open, draft, unmerged; head `fix/trade-history-deduplication` at `59dd6c5e2992a92e526ca6365ff43f27b5711e27`. Preserve this state.
- Rechecked PR #4: still open, unmerged; head `feature/validated-trade-volume-ranking` at `642a8b2e4d63e0d53be31190fd512891374cbfc0`. Preserve this state too.
- Neither experimental PR was merged or modified during this session.


### Cache hardening PR #85 merged — 2026-12-08 17:43 UTC
- PR #85 (`fix/reject-future-market-cache-timestamps`) merged by squash as commit `698e85a9f821ae3aa96ed943a09a5d8535d1bb4c`.
- Changes: `data/market3_metadata.py` now rejects cache records whose `cached_at_utc` is later than the current UTC validation time. Existing 14-day TTL and exact embedded `insCode` matching are unchanged.
- New `test_market3_metadata.py` covers future timestamp rejection, acceptance of a fresh exact-ID record, rejection of mismatched identity, and expiration after 14 days.
- PR workflow run #257 (`48121423768`) completed successfully; complete deterministic test suite and compile step passed. Main push regression run #258 (`48121585647`) was in progress at checkpoint.
- Independent inspection of run #146's actual `market3_metadata_cache.json`: 262 records, exact IDs, 141 F3 and 121 G3 group codes. Titles were placeholders, but usable market-group codes were present for all 262.

### Full-run queue transition after PR #85
- Run #146 (`48116219635`) scan succeeded; its backtest job `147667928265` remained in progress at checkpoint. Its scan artifact is `16193563983`.
- Run #147 (`48118305270`) was canceled by GitHub concurrency at 17:42:56 UTC while still pending. This is queue supersession, not a scan/test failure.
- The replacement run #148 (`48121585598`) is queued on main SHA `698e85a9f821ae3aa96ed943a09a5d8535d1bb4c`, which includes both PR #84 current-session `GetTrade` handling and PR #85 cache timestamp hardening.
- Run #148 is now the required live end-to-end validation: it should restore run #146's saved 262-record cache (prove nonzero cache hits and fewer live lookups) and exercise the current-session trade endpoint. Inspect row dates, fallback reasons, cancellation/unknown statuses, and daily-volume reconciliation before treating the trade-volume issue as fixed.
- Run #146 predates PR #84; its top-20 volume audits were all unverified and its 20 quote references were daily-history-session, not intraday. Do not use its technical shortlist as executable trade recommendations.
- The 500-session backtest in run #146 remains active; do not infer completion from the successful scan stage. Preserve its outcome and artifact once available.


### Follow-up verification — 2026-12-08 17:50 UTC
- Main regression run #259 (`48121670655`) completed successfully on main SHA `602864fa685422aabc76438a7a36d0733ca9693e`; deterministic test job `147673814760` passed. This is the main-branch post-merge confirmation for PR #85 and the project status checkpoint.
- Run #146 (`48116219635`) still has a successful scan job and an active independent backtest job `147667928265`. Its backtest is executing `run_backtest.py --max-per-universe 0 --lookback 500 --cost-bps 100`; the 50-minute step timeout and 60-minute job timeout remain in force. The backtest writes local partial checkpoints every five instruments and uploads reports/checkpoints in the following `if: always()` step. No backtest artifact is available yet; the run is not complete.
- The Actions job-logs endpoint returned Azure `BlobNotFound` for the still-running backtest log stream. This is a log retrieval limitation, not evidence of a Python/backtest failure. Job-step status confirms the backtest step is still active.
- Run #148 (`48121585598`) remains pending with no jobs started because the workflow-level concurrency group serializes the entire scan-plus-backtest workflow. Do not start a duplicate full scan or cancel #146. Once #146 ends, verify #148 begins on SHA `698e85a9f821ae3aa96ed943a09a5d8535d1bb4c`.
- Architectural improvement candidate (defer until #148 is safely running/completed): narrow concurrency serialization to the scan job only, so a long historical backtest does not block the next scheduled live scan. Before changing this, ensure no queued workflow created under the old workflow-level concurrency can overlap a new job-level-concurrency run. Preserve non-canceling behavior for scans. Evaluate backtest runner/minute limits before enabling parallel backtests.
- No changes were made to the workflow concurrency in this checkpoint.


### User-directed reliability follow-through — latest verification 2026-12-08 17:52 UTC
- Re-polled live GitHub Actions state after the previous checkpoint.
- Main HEAD is `dd3c14342856fb9fff5654526387c06616300d21`; main regression run #260 (`48123041816`) on that exact SHA completed successfully.
- Full scan run #146 (`48116219635`): scan job succeeded; backtest job `147667928265` remains in progress. Its scan artifact `16193563983` remains available (30,212,439 bytes). No backtest artifact exists yet.
- Full scan run #148 (`48121585598`) remains pending with no jobs started. The existing workflow-level concurrency group is confirmed to serialize the scan and backtest together. The scan workflow currently has a 40-minute job timeout, a 30-minute scanner-step timeout, and the backtest workflow has a 60-minute job timeout / 50-minute backtest-step timeout.
- No active run was canceled, no concurrency setting was changed, and no new full scan was launched. This is deliberate to avoid overlapping runs or losing the queued #148 validation before a safe migration plan exists.
- Required next validation remains unchanged: #148 must demonstrate a nonzero cache restore/hit count from #146's 262-record cache and live current-session `GetTrade` behavior with exact date/insCode checks, transparent fallbacks, cancellation/unknown-status accounting, and daily-volume reconciliation.
- Architecture decision: split scan serialization from backtest scheduling only after #146/#148 have reached terminal states, or after a migration that explicitly drains/safely supersedes the old workflow-level queue. Do not introduce a second concurrency group while old pending runs remain.


### Live continuation checkpoint — 2026-12-08 (latest GitHub re-poll)
- Main regression run #261 (`48124114155`) completed successfully on commit `7b1766532705b7586d7a4c51b5b4db6b96794e6c`. This is the latest observed main-branch regression result.
- Full run #146 (`48116219635`) remains `in_progress`: scan job `147654607083` succeeded; backtest job `147667928265` is still executing step 6, “Run walk-forward backtest on stock and fund shortlists”. Its checkpoint/artifact upload step is pending, so there is not yet a backtest artifact to inspect. Do not describe the overall run as complete.
- Full run #148 (`48121585598`) remains `pending` with no jobs started. It is the first live run on SHA `698e85a9f821ae3aa96ed943a09a5d8535d1bb4c`, containing PR #84 current-session trade-route validation and PR #85 future-cache-timestamp rejection. It remains blocked behind #146 by the workflow-level concurrency group.
- Full run #147 (`48118305270`) was canceled while pending by concurrency; it is not a scanner failure and has been superseded by #148.
- Re-read `data/trade_data.py` and `tests/test_trade_data.py` on current default branch. The historical session audit already treats nTran collision groups as incomplete even when the arithmetic volume sum happens to match; a matching total does not override ambiguous row identity. Tests cover canceled rows, mismatches, unknown status, exact duplicates, nTran collisions, fetch errors, and empty input. Preserve this fail-closed behavior.
- Re-read workflow configuration: workflow-level concurrency still serializes scan plus backtest. No concurrency migration or active-run cancellation was performed. Wait for #146 to reach terminal state, then allow #148 to run and validate cache reuse plus current-session GetTrade behavior before designing a safe split.
- No live trade-entry approval: the previously observed chronological score governance failed all tested horizons and remains not approved. Keep entry-review gate closed until independent validation passes.


## Storage retention and library audit — 2026-12-12

A storage audit found a large accumulation of GitHub Actions artifacts and
multiple large report archives in the ChatGPT personal Library. The repository
itself remains small (approximately 1.6 MB at the time of inspection).

Changes proposed on branch `maintenance/artifact-retention-library-audit`:

- Scanner report artifact retention: 14 days.
- Backtest artifact retention: 7 days.
- New independent weekly workflow
  `.github/workflows/storage-retention.yml`:
  - preserves at least the three most recently accessed Actions caches;
  - deletes only cache entries older than 30 days and beyond those three;
  - preserves the five newest `scan-*` immutable releases;
  - leaves `latest-report` and all non-`scan-*` releases untouched;
  - has manual dispatch and does not share the scanner concurrency group.
- The scanner workflow adds `actions: write` permission for the scheduled
  cache/release maintenance workflow. Scanner dispatch and scheduled triggers
  are unchanged.

Important safety limitation: ChatGPT Library files were inventoried, but no
Library files were deleted. Similar names and equal ZIP sizes do not prove
byte-identical contents; deletion is deferred until exact content identity
and the canonical audit copy can be verified. Preserve one current project
handoff/status document and the latest validated standalone PDF as reference
copies. The GitHub workflow cannot manage ChatGPT Library storage.

At audit time the repository contained 256 Actions artifacts, approximately
3.6 GiB across the pages inspected. Artifact expiry is handled by GitHub after
the new retention settings apply to newly uploaded artifacts; existing
artifacts retain their already assigned expiry unless manually deleted.
No existing artifacts or releases were deleted during this change.

Validation still required before merge:
- PR regression workflow must pass.
- Manually dispatch the storage-retention workflow once and inspect its
  summary before relying on scheduled cleanup.
- Confirm the next scanner run uploads reports with the new 14-day / 7-day
  retention values.


## 2026-12-12 continuation checkpoint — run 150, report freshness, and storage control

### Verified production run
- Main workflow run #150 completed successfully on 2026-12-12.
- 360 regular common-stock instruments and 7 special/odd-lot variants were classified (367 common-stock instruments total); 356 regular stocks received technical scores.
- The fixed 15-fund universe was scanned and scored (15/15).
- All 20 top-stock live quote requests were valid and from the 2026-12-12 intraday session.
- The standalone Persian investor PDF and 20 chart cards were generated.
- Run #150's backtest processed 165 instruments and 235,513 trades with zero execution/data errors.
- Important gate: composite/technical score governance did NOT pass the independent temporal validation. Entry review must remain disabled; scores are research rankings, not buy signals. The current-shortlist historical test also has survivorship/selection limitations and must not be used to reverse or recalibrate scores blindly.

### Corrected report freshness
- Audit found that run #150's PDF showed the last complete daily close (e.g. لبوتان 4,540) while a valid same-day live last trade was 4,670.
- PR #87 was merged as commit 04f9c676c2f7cb9d55a6e64b1cf81941a52e7f75.
- Investor trade-plan exports and PDF cards now separate the last complete daily close from live last/current indicative close, show quote date/time and price difference, and flag daily-derived entry/stop/target levels for recalculation when the live quote is newer.
- This change does not compute indicators from intraday quotes and does not open the fail-closed entry-review gate.
- The complete deterministic test suite passed (303 tests) before merge; the post-merge regression suite also passed.

### Storage retention and scan cadence
- Before cleanup, 258 active workflow artifacts occupied approximately 3.77 GB.
- Storage retention run #3 completed successfully: 246 artifacts deleted, approximately 3,405.2 MB freed, 12 artifacts retained (approximately 363.6 MB at verification).
- The policy keeps the latest 3 screener artifacts, latest 3 backtest artifacts, one recent diagnostic per class, and all artifacts created within the previous 24 hours. Five scan releases are retained; latest-report is preserved.
- Cleanup now runs daily after the scheduled market scans (10:30 UTC / 14:00 Tehran). Timeout is 20 minutes. Manual workflow dispatch defaults to dry-run.
- Scanner schedule is now twice each Tehran market day, Saturday through Wednesday: 07:30 UTC (11:00 Tehran, intraday) and 09:15 UTC (12:45 Tehran, after close). Manual workflow_dispatch remains enabled; concurrency still prevents overlapping full scans.
- A post-merge main scan run #151 was started by the merge push and was still in progress at this checkpoint. Its TSETMC primary/mirror probes passed and the metadata cache restored successfully.

### Next required work
1. Verify run #151 and inspect its new PDF to confirm live prices and stale-level warnings appear correctly.
2. Verify the follow-up storage-retention run and keep artifact count/size bounded after the next two scheduled scans.
3. Investigate score-governance failure with a point-in-time universe and a leakage/survivorship audit; do not enable entry review until validation passes.
4. Continue the full-market coverage audit: current MarketWatch classification is 367 common-stock instruments, not yet reconciled against the earlier ~700-symbol expectation.
5. Keep the Tehran stock scanner as priority #1; do not let the separate options project delay or destabilize it.


## 2026-12-12 follow-up — full-current-universe validation and investor live-quote handoff

### Verified report handoff defect and fix
- Run #152's `live_quote_summary.json` and `live_quote_shortlist.csv` showed 20/20 valid same-session quotes, including لبوتان 4,670 versus the last complete daily close 4,540.
- The PDF nevertheless displayed `not_recorded`. Root cause: `build_candidate_lists()` exported only a nested `live_quote` object (which scanner results did not populate) and omitted the flattened validated quote fields and daily-history date required by the investor presentation.
- PR #89 merged as commit `41bcc56db0d014ce422fd84e031a789cd288b086`. Candidate JSON now preserves live quote status, last/current close, quote date/time, session mode, market state, source/error, and daily history date. The PDF should now show live quote and a `requires_recalculation` warning when intraday quote date is newer than daily OHLC history.
- PR #89 deterministic regression: 303 tests passed. Post-merge verification is pending in scanner run #154; run #153 was already queued before PR #89 merged and does not contain this fix.

### Broader technical-score validation
- PR #88 merged as commit `f0d2af69ea6ddda9d9388011bf3c7984ac9440d7`.
- Adds a separate, non-blocking `universe-validation` job after successful scans (after-close schedule, manual run, or code-push run). It evaluates the bullish technical score across every regular common stock in `regular_common_stocks.csv`, not only the top-150 shortlist.
- Uses causal trailing indicators through each signal date, next-session open entry, 5/10/20-session close exits, 100 bps round-trip cost, and the existing chronological holdout with exit-date embargo and same-date cross-sectional diagnostics.
- It explicitly reports current-constituent survivorship bias; this is not yet a true point-in-time historical universe. It does not fit weights on the holdout, change score weights, or enable entry review.
- Adds a MarketWatch filter audit for `market=0,1,2,4`, comparing common-stock instrument IDs and flow/group-code distributions. It does not silently merge new market-filter results into the production universe; missing IDs are emitted for reconciliation.
- PR #88 deterministic regression: 308 tests passed.

### Market universe counts from run #152
- MarketWatch returned 647 distinct `yVal=300` common-stock instrument rows.
- Current classifier split these into 359 regular common-stock instruments, 279 compensation-market variants (F3/G3 with exact base-symbol matches), and 9 odd-lot variants; 0 unresolved special variants.
- These are instrument rows, not 647 distinct issuers. The market-filter audit still needs to confirm whether market-specific filters reveal any additional regular equities beyond market=0.

### Beginning durable point-in-time universe collection
- PR #88 adds a yearly `universe-history-YYYY` release archive, preserving dated snapshots of all yVal=300 rows (regular plus special variants) from successful after-close/manual/push scans.
- The archive is not yet verified; run #153 should create the first 2026 asset. Future snapshots will support point-in-time membership tests, but cannot retroactively reconstruct past delisted constituents.
- Storage retention preserves this yearly release; the new `tehran-stock-universe-validation` artifact retains only the latest diagnostic.

### Active verification runs
- Scanner run #153 (`f0d2af69...`) was in progress after PR #88 merge; it includes the new non-blocking universe-validation job and first universe archive snapshot, but not the PR #89 PDF handoff fix.
- Scanner run #154 (`41bcc56d...`) was queued after PR #89 merge and is the first run expected to verify the corrected live-quote PDF card end-to-end.
- Keep entry review disabled until the expanded validation passes a separate governance standard and point-in-time universe data is sufficient. Scores remain research rankings, not buy signals.


### 2026-12-12 governance and MarketWatch audit hardening follow-up
- PR #91 merged as `02bcbf998594f3c4f03f7f4656d881827891881e`: market-filter audit now preserves long TSETMC `insCode` values exactly, reports all market=0 common-stock IDs and full market-specific additions, and flags incomplete filter coverage. Regression suite: 309 passed.
- PR #92 merged as `e220a92323282ffbd86f9e7b57da5bc12e4c9971`: full-universe validation now reports a predeclared technical-score governance result. All 5/10/20-session holdout horizons must pass minimum sample, symbol/date coverage, daily Spearman, positive-day fraction, positive top-minus-bottom net-return spread, and exit-date embargo requirements.
- Even if directional thresholds pass, `entry_review_eligible` remains false while only current constituents are available; point-in-time universe reconstruction is mandatory before entry review. Regression suite: 311 passed.
- Run #153 is the first execution with the separate full-current-universe validation job and yearly universe archive; it was still in progress at this checkpoint. The next non-cancelled scan after #153 is expected to contain both the live-quote candidate-export fix and MarketWatch ID hardening; verify its PDF and validation artifact before claiming end-to-end success.


## 2026-12-12 live continuation checkpoint — runs 153–156 and score-governance result

This section supersedes the earlier statements above that runs #153/#154 were
still pending. Current default branch and Actions were re-polled directly.

### Verified repository and regression state
- Default branch: `main`; repository remains public.
- Current HEAD at checkpoint: `2f9c05a48eef3ce78c2bf6e5a6ee5adc8480d0e0`
  — "Record market audit hardening and explicit score governance".
- Latest PR regression run #296: run ID `48993087343`, conclusion
  `success`, on the current HEAD. PR #92 was merged; PR #91 was merged.
  PR #92's pre-merge regression run #294 also passed. The checkpoint records
  311 deterministic tests passed.
- PR #90 ("Harden MarketWatch universe audit identifier handling") is closed
  but not merged; do not treat it as production code.

### Verified full scanner run #156
- Run URL:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/48993069057
- Run ID `48993069057`, scanner commit `e220a92323282ffbd86f9e7b57da5bc12e4c9971`.
  Scanner, universe-validation, and backtest jobs all completed successfully.
- Main stock scan: 359 regular common-stock instruments; 355 scored;
  268 strong, 78 watch, 4 insufficient-history; 0 scan errors.
- Candidate lists: 20 top stocks; 0 eligible for entry review, 5 watchlist,
  10 no-entry. Do not reinterpret a high technical or heuristic signal-quality
  score as a calibrated probability or actionable buy signal.
- Stock chart pack: 20/20 generated, 0 failures. Fund universe: 15/15 scanned
  and 15/15 fund charts generated. Critical report validation passed and the
  Persian investor PDF was generated.
- Rights (yVal=301) remain isolated from common stocks: 59 instruments,
  0 scored due to insufficient history, diagnostic-only and execution blocked.
- Scan summary snapshot: 643 yVal=300 instrument rows = 359 regular + 284
  special variants. Earlier run #152 recorded 647 rows = 359 regular +
  279 compensation-market variants + 9 odd-lot variants. These are instrument
  rows, not issuer counts. The changing special-row total must be reconciled
  against the MarketWatch filter audit; do not silently add special variants
  to regular-stock rankings.
- The scanner stage reported 993.6 seconds (about 16.6 minutes), within its
  30-minute step timeout.

### Full-current-universe validation and backtest — important negative result
- Run #156 universe-validation covered 359 current regular common stocks,
  350 completed symbols, 284,523 trade observations, and 0 data errors.
- Its chronological test holdout was adverse to the current technical score:
  - 5 sessions: score/return Spearman -0.0585; positive-day fraction 44.57%;
    top-minus-bottom return spread -0.4263%.
  - 10 sessions: Spearman -0.1162; positive-day fraction 35.87%;
    spread -0.7238%.
  - 20 sessions: Spearman -0.1842; positive-day fraction 27.17%;
    spread -1.0994%.
- The separate shortlist backtest processed 165 instruments, 235,617 trades,
  13,455 summary rows, and 0 execution/data errors. However, the predeclared
  score-governance result was `not_approved` at all three horizons:
  daily composite Spearman -0.0417/-0.0860/-0.0996 and top-bottom spreads
  -0.6437%/-1.6548%/-2.3797% for 5/10/20 sessions.
- `entry_review_enabled=false`, `research_ranking_gate_passed=false`,
  `probability_calibration=not_performed`, and
  `strategy_profitability_approval=false`. The governance explicitly says
  not to promote candidates to entry review. Keep this gate closed.
- The validation uses current constituents only:
  `point_in_time_universe=false`, survivorship bias present. The yearly
  universe archive now records snapshots prospectively, but cannot recreate
  delisted historical constituents retroactively. Do not fit/reweight on the
  holdout or claim an unbiased historical result.

### Report freshness and trade eligibility limitations
- The run's candidate cards carry same-session live quote fields separately
  from the last complete daily candle. Where the live quote is newer, the
  daily-derived entry/stop/target levels are explicitly marked as requiring
  recalculation; they must not be used as current orders before recalculation.
- Detailed valid/canceled/unknown/duplicate trade-row reconciliation remains
  limited to the initial 50 top candidates. Other symbols are not entry-eligible
  until their trade-volume audit is complete. Block trades remain separate
  and are not merged into regular volume.
- The heuristic signal-quality score is not a probability of success. Keep
  that distinction prominent in all report outputs.

### Storage retention verification
- Storage-retention workflow run #7 (ID `48992304769`) completed successfully.
- It inspected 16 Actions caches and retained at least 3; no cache older than
  30 days needed deletion. It inspected 13 active artifacts, retained 12,
  deleted 1 old artifact (71.3 MB), and reported 0 deletion failures.
- It retained all 5 `scan-*` releases and preserved `latest-report`.
- New run #156 artifacts:
  - screener reports ID `16626229219`, about 30.4 MB, expires 2026-12-26;
  - universe validation ID `16626827664`, about 28 KB, expires 2026-12-19;
  - backtest reports ID `16628626417`, about 75.2 MB, expires 2026-12-19.
- ChatGPT Library cleanup remains deferred: do not delete similarly named
  files unless byte identity and the canonical retained copy are verified.

### Next actions — ordered
1. Inspect the run #156 `market_filter_audit.json` and instrument audit;
   reconcile market=0,1,2,4 additions, exact insCode values, and the 643 vs
   647 row variation. Preserve a clear distinction between regular equities,
   compensation-market variants, odd lots, rights, and funds. Do not expand
   production scope until each addition is verified.
2. Review the run #156 standalone PDF and candidate JSON end-to-end for live
   quote timestamps, stale-level warnings, explicit "wait/no entry" language,
   and the distinction between heuristic signal quality and probability.
3. Keep score governance fail-closed. Diagnose why the score ranks lower
   future returns in the holdout; use a strictly chronological train/validation
   process and a true point-in-time universe before any recalibration. Never
   tune weights against the holdout.
4. Extend trade-row reconciliation beyond the first 50 candidates before
   allowing any wider entry eligibility; retain fail-closed treatment of
   conflicting nTran rows and unknown/canceled statuses.
5. Keep the 30-minute scanner-step timeout, manual dispatch, twice-daily
   Tehran-market schedule, and shared no-overlap concurrency. Keep the stock
   scanner as priority #1; no options work may delay it.



## 2026-12-12 continuation checkpoint — PRs #93–#95 merged

This checkpoint supersedes any earlier statement that PR #93 or #94 remained
open. All three follow-up PRs below were merged only after their deterministic
regression workflow completed successfully.

### Merged production changes
- PR #93, merge commit `3abc68b30e211a790497201c5faea281a12f9f9d`:
  identical common-stock code sets returned by MarketWatch market filters
  0,1,2,4 are now explicitly inconclusive; incomplete filter coverage is
  distinguished from a completed retrieval.
  Regression run #298: `49008799589`, success.
- PR #94, merge commit `0821d7fa07859e88944fdc62c64d3c24fae333c7`:
  the market audit now fingerprints full normalized MarketWatch row payloads,
  records yVal instrument-type distributions and unique insCode counts by
  type, and preserves per-filter CDN/mirror source, HTTP status, response URL,
  and row count. It distinguishes identical common-stock code sets from
  identical full payloads. Audit remains diagnostic-only; production universe
  is not silently expanded.
  Regression run #300: `49009361528`, success; main regression #301
  (`49009503289`) also success.
- PR #95, merge commit `52dcb917357a7ef18998f9cf42223d7e4dda4a72`:
  historical full-universe validation now records causal trend, momentum,
  participation, and trend-strength family scores and reports each family's
  same-date cross-sectional Spearman mean and positive-day fraction separately
  for train and test partitions. This is diagnostic only; it does not change
  weights, rankings, entry eligibility, or probability claims.
  Regression run #302: `49009565253`, success.

### Current Actions state at checkpoint
- Scanner run #157, ID `49009204939`, on the PR #93 production commit:
  still running in the 30-minute scanner step when last checked.
- Scanner run #158, ID `49009503255`, was queued and then cancelled by the
  newer push-triggered run because GitHub concurrency allows one running and
  one pending run per group; newer pending work replaces older pending work.
- Scanner run #159, ID `49009642483`, contains PR #95 and is pending behind
  #157. This is the intended latest-code scan.
- Main regression run #303, ID `49009642465`, was in progress at checkpoint.
- Do not interpret a queued/pending scanner as a failed scan. Do not start
  another full scan while #157/#159 are active or pending.

### Volume-audit scope correction
- Current scanner code audits the top 100 technical candidates plus up to
  25 candidates from each of two horizon rankings, capped at 150 unique
  instruments. Historical trade-row sampling is limited to the top 20
  technical candidates and up to 2 prior sessions each.
- The investor-facing top-20 technical list is therefore within the default
  technical audit selection. Any symbol outside the bounded raw-trade audit
  remains explicitly marked with volume expansion excluded; it cannot pass
  the volume evidence gate merely from an unaudited volume indicator.
- Earlier checkpoint wording that the raw-trade audit was limited to the
  initial 50 candidates is stale and superseded by this verified code review.

### Remaining limitations — deliberately fail closed
1. Market coverage is not yet proven complete. Run #156 had 643 yVal=300
   instrument codes returned for each requested filter. PR #94 adds full
   payload fingerprints and type counts; the next full-universe validation
   artifact must be inspected before deciding whether market=0 already means
   all markets or the API ignores the market parameter. Do not add market
   filters to production scoring without evidence.
2. The technical score had inverse association with forward returns on the
   previous holdout. PR #95 supplies per-family diagnostics, but no family
   weights are changed until training/validation evidence is evaluated without
   reusing the test holdout. Keep score governance and entry review disabled.
3. Historical point-in-time universe data is only being accumulated
   prospectively in yearly `universe-history-YYYY` releases. It cannot
   reconstruct delisted constituents before the first archived snapshots.
   No unbiased historical full-market claim or score-governance approval is
   permitted until enough snapshots and a point-in-time validation pipeline
   exist.
4. The full-universe run still tests current constituents for historical dates
   and is survivorship-biased. Keep this explicit in every validation report.
5. Current live quote versus last completed daily candle must remain separate;
   any levels derived from an older daily candle are not current orders until
   recalculated from validated live data.
6. Codal enrichment remains optional/off by default; it must never block the
   core scan. Block/canceled trade rows remain separate, lightly used as
   evidence only, and must not be merged into regular traded volume.

### Preserved operating constraints
- Manual `workflow_dispatch` remains enabled.
- Two Tehran-session schedules remain enabled (11:00 and 12:45 Tehran).
- Scanner step remains capped at 30 minutes; job timeout is 40 minutes.
- Main scanner concurrency remains no-overlap, `cancel-in-progress: false`.
- Storage cleanup remains independent of the scanner queue.
- Public repository and free-only execution remain the design constraints.
- Scanner is priority #1; no options workflow may delay it.

### Next execution sequence
1. Let run #157 finish and inspect its scanner logs/artifacts.
2. Let run #159 execute the latest merged PR #94/#95 code; inspect
   `market_filter_audit.json` full payload hashes, yVal distributions,
   source metadata, and new per-family train/test metrics.
3. Compare the family metrics only on the train partition to identify
   hypotheses; keep the test partition sealed for final evaluation.
4. Build a prospective point-in-time validation pipeline only after enough
   daily universe snapshots have accumulated; do not pretend historical
   delisted membership can be reconstructed retroactively.
5. Recheck PDF/candidate data freshness and top-20 volume audit status from
   the latest completed scan before any report is treated as actionable.



## 2026-12-12 workflow reliability follow-up — PR #96 merged

- PR #96 merge commit: `810a70e0e9ed29e733d751c90ce4b0cac92706f0`.
- Main-branch pushes now run deterministic regression tests only when Python,
  requirements, or workflow files change. Pull requests targeting main still
  run the full suite. This prevents a status/documentation-only commit from
  canceling an in-flight code regression run.
- PR #96 test run #306 (`49009801642`) passed: 314 tests.
- Main regression run #304 (`49009695200`) passed: 314 tests.
- Main regression run #307 (`49009910168`) is running on the merged PR #96
  revision; it is expected to be the last redundant workflow-only regression.
- Node.js 20 deprecation warnings from older `actions/checkout@v4` and
  `actions/setup-python@v5` remain non-fatal. Consider updating action major
  versions in a separate reviewed change after confirming compatible releases;
  do not mix that maintenance with scanner data/model fixes.
- Scanner #157 (`49009204939`) was still executing its 30-minute scanner step
  at the last poll. Latest-code scanner #159 (`49009642483`) remains pending
  behind it. The #158 run was superseded while pending by the newer commit;
  do not start extra runs.



## 2026-12-12 point-in-time archive metadata fix — PR #97 merged

- PR #97 merge commit: `51258f7e999836ea8a057f4a9b587a7ef6cc4d17`.
- New `data/universe_snapshot.py` now builds the archive using exact
  `ins_code` identity, preserves regular/special classification, removes
  invalid IDs separately from duplicate IDs, and records UTC capture time,
  Tehran-local session date/year, run ID, and capture type.
- Yearly `universe-history-YYYY` release tags now use the Tehran-local year,
  preventing UTC/Tehran year-boundary misclassification.
- Captures are labeled `scheduled_after_close`, `manual_dispatch`, or
  `push_triggered`; future point-in-time research can prefer the scheduled
  after-close snapshot for each session date.
- PR #97 deterministic regression run #309 (`49010117853`) passed:
  317 tests.
- Main regression run #310 (`49010242030`) is queued on the merged revision.
- Latest-code scanner run #160 (`49010241019`) is pending behind run #157.
  Run #159 was superseded while pending by the newer #160; this is normal
  single-pending-run concurrency behavior, not a scan failure.
- Scanner run #157 (`49009204939`) was still executing at the last poll.
  Wait for it to finish before expecting #160 to start.



### Final regression confirmation for PR #97
- Main regression run #310 (`49010242030`) completed successfully after
  PR #97 merge: 317 tests passed.
- The snapshot timezone module, workflow integration, and tests are therefore
  present on main and compile/test cleanly.


## 2026-12-12 independent investor-report architecture — PR #98 merged

- PR #98 merged to `main` as `f94d0a8481fb7e4f452873717d0b7239250902b7`.
- PR regression run #313 passed: Python compilation succeeded and all 321
  deterministic tests passed. Main-branch regression run #314 also passed
  all 321 tests.
- The core scanner now defaults to `SCANNER_INLINE_REPORTS=0`. It does not
  render stock chart packs, top-20 investor dashboards, PDF pages, or fund
  chart packs during the market scan. Core market data, scoring, rankings,
  candidate lists, fund summaries, universe audits, and snapshots remain.
- The main workflow's critical-output validation now checks only core
  structured outputs and market-universe files. PDF and chart manifests are
  no longer required for scanner success. Core ZIP/release publication is
  warning-only and cannot invalidate a successful core scan.
- After the core report artifact is uploaded, the scan workflow dispatches
  `.github/workflows/investor-report.yml` on a separate runner. Dispatch
  failure is warning-only. The report workflow downloads the exact source
  run's artifact, refreshes daily history only for the unique top-20 ranked
  stocks, builds the investor chart cards and Persian PDF, and uploads a
  separate 14-day report artifact.
- The optional report workflow also supports manual `workflow_dispatch`
  with a required source `run_id`. Manual reruns do not overwrite
  `latest-report` by default; only the automatic fresh-scan handoff passes
  `publish_latest=true`.
- Generic fund chart packs are deferred from the core scan. Fund scanning and
  structured fund candidate outputs remain in the core run; stock investor
  charts/PDF focus on the top 20 stock candidates.
- No scoring weights, market-universe filters, trade gates, or entry-review
  governance were changed by PR #98.
- Baseline from pre-separation scanner run #157: core scanner stage took
  723 seconds (12.1 minutes); it rendered 20 generic stock charts, 20
  investor dashboards/PDF cards, and 15 fund charts. The new architecture
  moves this rendering and its additional top-20 history requests to a
  separate workflow. The exact runtime improvement must be measured on the
  first post-merge scan; do not claim a measured speedup until run #161
  completes.
- Latest post-merge Actions at this checkpoint:
  - Main regression run #314 (`49011736770`) completed successfully:
    321 tests passed.
  - Scanner run #161 (`49011736748`) is pending behind run #157 because
    the existing workflow-level no-overlap concurrency group remains held
    until all jobs in #157 finish.
  - Scanner run #160 (`49010241019`) was superseded/cancelled by the newer
    PR #98 merge push; this is expected pending-run replacement behavior.
  - Run #157 scan job succeeded and universe-validation succeeded; its
    separate backtest job was still in progress at the last poll.
- Next verification steps:
  1. Let #157 finish and allow #161 to start; do not dispatch another scan.
  2. Verify #161 scanner job completes with the new report-free core outputs
     and compare scanner-stage duration/RAM to the 723-second baseline.
  3. Confirm the scan job successfully queues the Optional Investor Report
     workflow, then inspect its top-20 history recovery, 20-card PDF,
     Persian RTL/font validation, chart validation, and separate artifact.
  4. Confirm a report-generation failure would remain isolated from the core
     scan (workflow is independent; do not add report files back to critical
     validation).
  5. Preserve manual scanner dispatch, twice-daily schedule, 30-minute
     scanner-step timeout, no-overlap scan concurrency, and free-only usage.


## 2026-12-13 follow-up — PR #99 isolates walk-forward backtest

- PR #99 merged to main as `bcc16c26acedd0dfff821869259d29707735c8e8`.
- Root cause in run #161: the core scan and universe validation succeeded, and
  the optional investor PDF workflow succeeded. The overall scan workflow was
  marked failed only because the attached 50-minute historical backtest step
  timed out after processing 150 of 165 shortlist instruments.
- The previous workflow-level concurrency group covered scan plus backtest,
  so this unrelated long backtest held the next scheduled/manual scan queue.
- Removed the backtest job from `.github/workflows/main.yml`. The core scan
  now queues `.github/workflows/backtest-report.yml` after the shortlist
  artifact is uploaded. Queue/dispatch errors are warning-only and do not
  invalidate the live scan.
- Added a standalone manually rerunnable backtest workflow taking the exact
  completed scanner `run_id`; it downloads that run's artifact, uses a
  separate `tehran-stock-backtest` concurrency group, retains periodic
  checkpoints, uploads results even on timeout, and has a 65-minute step /
  75-minute job timeout.
- The live scanner's own no-overlap concurrency remains unchanged. Investor
  PDF is still a separate workflow. Thus the scanner, PDF report, and
  historical backtest now have independent failure/runtime boundaries.
- Main regression run #316 (`49030203076`) and post-merge scanner run #162
  (`49030203032`) were started on the merge SHA; results pending at checkpoint.
- Next: verify run #162's core scan success, confirm it queues both optional
  report workflows, check the separate backtest can finish all 165 instruments
  within the extended budget, and confirm the regression suite passes.


### Post-merge verification update — PR #99 / report QA

- PR #99's main-branch regression run #316 (`49030203076`) completed
  successfully on SHA `bcc16c26acedd0dfff821869259d29707735c8e8`:
  `compileall` passed and all 321 deterministic tests passed in 15.01 s.
- Live scanner run #162 (`49030203032`) has started on the same SHA. TSETMC
  primary/mirror probe step and metadata cache restore completed; the full
  scanner step is still running. Do not start another scan.
- Downloaded and inspected run #161's exact investor artifact (ID
  `16635525519`): PDF is 40 A4 pages, 9,798,009 bytes, includes 20 ranked
  candidate cards, 20/20 validated stock chart dashboards, 53 indicator
  fields per symbol, multi-timeframe/technical lookback/trade-plan CSVs,
  PersianSans font and RTL shaping. All 20 top-candidate histories were
  recovered with zero errors.
- The PDF explicitly keeps entry approval inactive because model validation
  is not yet passed. Volume audit remains unverified; the report says live
  price/liquidity must be rechecked. This fail-closed behavior is correct.
- Visual QA: Persian text shaping and the card/chart layout render correctly.
  Each stock currently spans two A4 pages; the narrative and indicator
  diagnostics are dense, and the four-panel chart is small at page scale.
  This is a future readability improvement, not a generation failure.
- Latest PDF direct asset:
  `https://github.com/smjamasebi-png/tehran-stock-scanner/releases/download/latest-report/investor_mobile_report.pdf`
  (generated for scanner run #161).
- Run #161's overall conclusion remains failure only because the old
  backtest-in-main job timed out at 150/165 instruments. Its scan, universe
  validation, and separate investor report all succeeded. The new PR #99
  architecture removes that coupling for run #162 onward.


## 2026-12-13 follow-up: report QA, backtest isolation, and validation findings

- Optional investor report workflow run #1 (`49017175769`) completed successfully
  for scanner run #161 (`49011736748`):
  - 20 unique top-ranked stock candidates processed.
  - 20/20 daily histories recovered; zero history errors.
  - 20/20 chart dashboards generated and validated; zero missing/failed charts.
  - Persian PDF created successfully (9,798,009 bytes; 40 A4 pages;
    embedded DejaVu Sans/PersianSans with RTL shaping enabled).
  - Report artifact: `tehran-investor-report-49011736748`, 15,093,201 bytes.
  - Latest PDF release asset:
    `https://github.com/smjamasebi-png/tehran-stock-scanner/releases/download/latest-report/investor_mobile_report.pdf`.
- Visual QA of the PDF found a few presentation issues: raw machine-readable
  status strings (e.g. `unverified`, `wait_for_deeper_pullback`), and a
  confusing recent-volume-audit count label. PR #100 localized known statuses
  and clarified the checked/requested session count. PR #100 merged as
  `24663f72073f651510bee6a87ae5a492913b4fda`; PR regression run #318 is
  executing at the time of this update. Earlier PR #100 branch run
  `49030393485` passed 322 tests.
- Important safety observation from the generated PDF: entry-review governance
  is disabled; the report explicitly does not authorize buys. Volume audit
  remains unverified for the displayed candidates, and corporate-action
  adjustment remains unverified. Keep these warnings and the disabled entry
  gate.
- Scanner run #161 succeeded at the scan job but the overall run failed because
  the old in-workflow backtest step timed out after 50 minutes at 150/165
  instruments. The failure was a timeout, not a scanner failure. Its
  corporate-action event feed was partial because two TSETMC flow endpoints
  timed out. The partial checkpoint/report artifact was uploaded.
- Follow-up commit `bcc16c26acedd0dfff821869259d29707735c8e8` removed the
  long backtest job from the main scanner workflow and queues it through
  `.github/workflows/backtest-report.yml` instead (65-minute step,
  75-minute job). Thus backtest duration/failure no longer determines the
  main scanner workflow result or holds its concurrency queue. Main scanner
  run #162 (`49030203032`) is testing this arrangement; a subsequent
  scanner run #163 (`49030580416`) is pending after the report-only PR #100
  merge.
- Runtime/memory comparison from actual telemetry:
  - Run #157 (old inline chart/report build): 723 seconds; peak Python RSS
    approximately 525 MiB; minimum system MemAvailable approximately 14.26 GiB.
  - Run #161 (reports deferred): 799 seconds; peak Python RSS approximately
    477 MiB; minimum system MemAvailable approximately 14.32 GiB.
  - Memory use was modestly lower, but elapsed scanner time was 76 seconds
    longer, so do not claim a runtime speedup. Market/network and newer
    diagnostic work may explain the difference; compare #162/#163 before
    changing runtime budgets.
  - Core scanner artifact reduced from about 30.4 MB (run #157) to 1.10 MB
    (run #161); the optional investor report artifact is separate at 15.1 MB.
- Full-current-universe validation artifact from run #161:
  - 359 regular common-stock symbols; valid daily histories completed for 350;
    zero per-instrument history errors; 284,589 trade observations across
    304 signal dates.
  - The four requested MarketWatch `market` values (0, 1, 2, 4) returned
    identical normalized payload hashes and identical common-stock code sets:
    643 `yVal=300` instrument codes. This is inconclusive about whether the
    API honors the market parameter and does not prove complete market coverage.
    The 643 are instrument IDs (regular plus special variants), not 643
    distinct companies. Preserve the explicit caveat; do not claim the
    expected ~700 listed companies are all covered.
  - The predeclared chronological holdout failed directional score governance
    at all required horizons. Test partition mean daily cross-sectional
    Spearman: -0.0190 (5 sessions), -0.0464 (10), -0.0571 (20);
    top-minus-bottom net-return spread: -0.3865%, -0.7540%, -1.1329%;
    positive-day fraction: 44.57%, 33.70%, 27.17%. The score buckets were
    monotonically weaker at higher scores in the test partition.
  - The model's entry-review gate correctly remains disabled. Do not reverse
    score direction, retune weights, or otherwise fit against this test
    partition. Any feature/weight investigation must use training data only,
    introduce a new internal chronological validation split, and preserve a
    future untouched holdout. Point-in-time universe reconstruction is also
    still unavailable and survivorship bias remains.
- Next:
  1. Verify main scanner run #162 and the independent backtest workflow
     dispatched from it; compare its runtime and artifact outputs.
  2. Verify PR #100 regression run #318 and the next investor PDF after merge.
  3. Investigate score-family behavior using training-only nested temporal
     validation; keep entry-review disabled until a new untouched holdout and
     point-in-time universe test pass.
  4. Continue market-universe reconciliation independently; identical
     MarketWatch filters are not proof of full-market coverage.


## Continuity checkpoint — 2026-12-18 (verified from GitHub)

This checkpoint supersedes earlier "latest state" statements where they conflict.

### Current repository and latest main commit
- Repository: `smjamasebi-png/tehran-stock-scanner` (public); GitHub connection verified with admin/push permission.
- Default branch: `main`.
- Latest main HEAD: `e5f2e17da768f578351a6ed86155bcc0d44c7d65`
  — `Bound TSETMC market and history request retries` (2026-12-17 18:45 UTC).
- The commit bounds MarketWatch requests to two direct attempts per host with 5s connect / 12s read timeouts, disables nested adapter retries for these requests, handles connect/read timeouts, bounds daily-history attempts, and pins workflow actions to reviewed SHAs.
- PR regression workflow run `50129906924` on this commit succeeded. This verifies the regression suite, not a successful live scan.

### Latest production scanner run — verified failure
- Run #50129907100:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/50129907100
- Tested main commit: `e5f2e17da768f578351a6ed86155bcc0d44c7d65`.
- Dependency installation and the separate primary/mirror connectivity probe succeeded.
- The actual scanner later failed at `get_market_watch(instrument_types=None)`: the primary `cdn.tsetmc.com` had two connection timeouts; the mirror `cdn10.tsetmc.com` failed DNS resolution. The scanner correctly failed closed before generating candidate reports; it did not use stale prices or issue unsupported signals.
- Scanner job ID: `154576358266`. Runner had about 14 GiB available memory and 87 GiB disk available at start; this failure is not evidence of memory exhaustion or the historical native crash.
- The independent universe-validation and optional report/backtest dispatches were skipped because the core scan failed.
- Therefore, the latest verified successful full production scan remains the Dec 14 scan #167 recorded above. Do not describe the Dec 17 run as successful.

### Latest diagnostic-branch run — do not confuse with production
- Full market scanner diagnostic run #50251544161 (Dec 18):
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/50251544161
- Branch: `feature/investor-ready-multihorizon-report`, head `769b308009b3ed1faf2b7b3ab29d65a7caabdb58`.
- Full test suite passed; the separate TSETMC probe failed at the primary host and the scanner step was skipped.
- Indicator regression run #50251544243 on that branch succeeded.
- This branch is substantially diverged from main (compare reports 206 commits ahead and 261 behind; merge base `3489ea404540bda1429f2dfefc7a09c12c1f5d32`). Its old diagnostic workflow/code must not be merged wholesale into main. Main already contains the newer bounded-retry implementation.

### Current open PRs observed
- PR #106 `fix/backtest-network-circuit-breaker`: open, draft, optional backtest only; stops an optional walk-forward run after repeated transport failures and preserves explicitly partial outputs. It does not repair the live scanner's MarketWatch outage. Review tests before any merge.
- PR #102: excludes malformed close-outside-range OHLC bars from validation.
- PR #101: nested training-only validation for score research; outer holdout must remain untouched.
- PR #54: first-stage leveraged ETF options scanner foundation. This is secondary and must not delay or interfere with the Tehran stock scanner.
- PRs #48, #47, #45, #44, #4, and #1 also remain open. Do not merge experimental PRs without explicit user approval; preserve PR #1 open/unmerged.

### Outstanding research and safety gates
- Market coverage is still unresolved. The Dec 14 checkpoint reports 650 exact instrument codes (360 regular common-stock rows + 290 special-market variants) and explicitly does not establish coverage of approximately 700 distinct listed companies. Continue independent reconciliation against authoritative exchange/market listings; identical MarketWatch filter payloads are not proof of completeness.
- The Dec 14 chronological holdout failed directional score governance. Keep `entry_review_enabled=false`; do not reverse score direction or tune weights against the failed outer holdout. Use training-only nested temporal validation and require a new untouched future holdout before reconsidering entry approval.
- The user-approved fund scope remains equity, leveraged, and saffron funds only, with the user's explicit exclusions and symbol/insCode verification. Do not spend disproportionate time on block/cancellation research.
- Preserve the manual workflow trigger, twice-daily Sat–Wed schedule, non-overlap concurrency, 30-minute scanner-step cap, zero-cost constraint, and independent optional backtest/report workflows.

### Next actions (priority order)
1. On the next appropriate trading-day run, verify the live main-branch scan end-to-end. If TSETMC is unavailable again, inspect source-specific logs and assess a short, strictly bounded retry cycle across primary/mirror; never substitute stale MarketWatch prices for live signals.
2. Continue the independent full-market coverage audit and report instrument IDs separately from distinct companies and special-market variants.
3. Review PR #101's training-only validation methodology without touching the outer holdout; preserve the entry gate until independent validation passes.
4. Review PR #102 and PR #106 on their own merits and test results; do not merge without the user's approval.
5. Keep options work isolated and secondary.
6. Update this checkpoint with the next exact main commit, workflow run, conclusion, and artifact IDs after verification.


### Follow-up work started — PR #107 (2026-12-18)
- Created draft PR #107:
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/107
- Branch: `fix/marketwatch-bounded-failover-retry`; head commit:
  `edfc5d52ef43d9766ee364f816e97cada547c265`.
- Changes are limited to `data/market_data.py` and `test_market_data_unit.py`.
- Adds exactly one additional bounded primary/mirror retry cycle only after transient transport/provider failures. Existing 5s connect / 12s read timeouts, two attempts per host per cycle, no nested adapter retries, and fail-closed behavior are preserved. Malformed/empty payloads do not trigger a network retry cycle.
- Adds a deterministic test for primary connect timeouts, mirror DNS failure, and successful recovery on the second cycle.
- PR regression run #50271438202 was observed queued at the time of this checkpoint. Do not mark the change tested/passed until the run completes and its result is inspected.
- PR is draft and unmerged. Do not merge automatically. Next action: inspect run #50271438202, fix any test failures, and then review the PR diff before deciding whether to mark ready for review.


### PR #107 validation update — 2026-12-18
- Full GitHub Actions regression run #50271438202 completed successfully on PR head `edfc5d52ef43d9766ee364f816e97cada547c265`.
- Exact pytest result from job log: **326 passed in 15.29s**; Python compile step also passed.
- GitHub PR API reports `mergeable=true`, `mergeable_state=clean`; compare indicates the PR branch is one documentation-only main commit behind and two commits ahead. The code diff remains limited to the two intended files.
- Keep PR #107 open and unmerged pending owner review; passing deterministic tests does not establish live TSETMC recovery. Next live scan must verify MarketWatch source, row counts, symbol coverage, and freshness before trusting reports.
- Review note: PR #101's nested validation implementation keeps the outer test partition separate and derives its inner split from outer training rows only. It remains unmerged and needs its own regression run plus artifact-level review; do not tune against the failed outer holdout.
- PR #102's OHLC close-range filter is a narrow data-quality correction with a targeted regression test; it also remains draft/unmerged pending its complete test run.


## Continuity checkpoint — 2026-12-18 (follow-up audit)

### Verified default branch and outstanding live issue
- Current `main` HEAD verified from GitHub: `33445a8bd3fce19e24e1774ddcbbf9f072266516`.
- The preceding full production scan remains run `50129907100` on
  `e5f2e17da768f578351a6ed86155bcc0d44c7d65`; it failed at the actual
  MarketWatch download after the lightweight connectivity probe. No newer
  production scan was present in the latest Actions run listing checked here.
- The scanner still fails closed on MarketWatch errors; do not generate or
  trust fresh buy candidates from stale quotes.
- Main workflow inspection confirms: manual `workflow_dispatch` remains;
  scheduled scans are Sat–Wed at 07:30 and 09:15 UTC; concurrency prevents
  overlap; scanner step is capped at 30 minutes. The separate optional
  backtest and investor-report workflows are dispatched only after a
  successful core scan.

### PR review evidence
- PR #107 remains open, draft, unmerged, and mergeable. Its regression run
  `50271438202` completed successfully: compile passed and **326 tests passed
  in 15.29s**. The bounded second primary/mirror cycle is deterministic-test
  validated only; live TSETMC recovery remains unverified.
- PR #101 regression run `49030875972` completed successfully. Diff review
  confirms its inner chronological validation derives exclusively from outer
  training rows and applies an exit-date embargo. It does not authorize
  tuning against the failed outer test partition.
- PR #102 regression run `49368869310` completed successfully. Diff review
  confirms close-out-of-range OHLC bars are now excluded rather than merely
  counted. Both PRs remain open/unmerged pending explicit owner approval.

### Newly identified universe-audit weakness and corrective PR
- `data/universe_snapshot.py` previously deduplicated exact `ins_code`
  values with regular rows taking precedence, but silently discarded any
  conflicting ticker/name/company metadata on duplicate codes.
- Its audit reported instrument-code count only. This could be misread as a
  company count, even though `ins_code` identifies an instrument and ticker
  symbols are not guaranteed to map one-to-one to companies.
- Created branch `fix/universe-snapshot-identity-audit` and prepared a
  focused correction:
  - keep exact `ins_code` deduplication and regular-row precedence;
  - report duplicate identity disagreement groups and a bounded sample of
    fields that disagree;
  - report ticker-symbol count separately;
  - report distinct company count only when a recognized company-identifier
    field is explicitly present and duplicate identities do not conflict;
    otherwise keep it null with an explicit unavailable/conflict status;
  - add regression tests for conflicting duplicate identities and metric
    separation.
- Commits on the branch:
  - `127f598c357d6c130f5513ffc75627db378f4d7e` — audit universe snapshot
    identity disagreements.
  - `07c42b69bd85936e0219b16b9fe43d5a32066cd3` — test explicit universe
    identity audit fields.
- Validation is pending GitHub Actions on the draft PR. Do not merge before
  its full regression run passes and the user explicitly approves.
- This correction improves audit transparency; it does not prove complete
  exchange coverage or create a verified distinct-company count when the
  source lacks a company identifier.

### Next actions
1. Open a draft PR for the universe identity-audit correction and inspect its
   complete regression run, including the new tests.
2. Keep PR #107, #101, #102 and the new audit PR unmerged pending owner review.
3. On the next appropriate Tehran trading session, verify live MarketWatch
   source, payload row count, quote freshness, regular/special universe counts,
   and report artifacts on `main`. Do not dispatch a live market scan on a
   market holiday merely to test connectivity.
4. Continue authoritative market-listing reconciliation; report instrument
   codes, ticker symbols, and distinct companies as separate measures.
5. Keep `entry_review_enabled=false` until a new untouched future holdout
   and point-in-time universe validation pass.


### PR #108 follow-up terminology and test hardening
- First complete regression run for PR #108 passed: compile succeeded and
  **327 tests passed in 18.31s** (run `50272171238`).
- Review found the phrase "verified company identifier" overstated what the
  function can establish from an input column. Updated audit wording to
  `recognized_identifier_available` / `unavailable_no_recognized_company_identifier`;
  a company count remains null when duplicate instrument rows disagree on a
  company identifier.
- Added a positive regression case: three instrument codes sharing two
  recognized company IDs must report 3 instruments and 2 distinct companies.
- New branch head now includes these follow-up commits and requires a fresh
  complete regression run; the earlier 327-pass run does not cover the newest
  head. PR remains draft and unmerged.


### Historical universe-count reconciliation — 2026-12-18
- Reviewed actual successful scanner job logs for runs `49271738901` (14 Dec,
  after close), `49523824336` (15 Dec, after close), and `49753192453`
  (16 Dec, intraday).
- Observed counts:
  - 14 Dec: 650 yVal=300 instrument rows = 360 regular common stocks +
    290 special variants (282 compensation variants and 8 odd-lot variants).
  - 15 Dec: 639 yVal=300 instrument rows = 364 regular common stocks +
    275 special variants (269 compensation variants and 6 odd-lot variants).
  - 16 Dec intraday: 374 yVal=300 instrument rows = 365 regular common stocks
    + 9 special variants (all 9 odd-lot variants).
- Important correction: the intraday reduction is in special trading
  variants, not in the regular common-stock scoring universe. The number of
  regular common stocks queued for scoring remained stable at 360–365 across
  these three runs. Therefore the 16 Dec run is not evidence that 265 regular
  shares were omitted; it is evidence that intraday MarketWatch may not expose
  all special/compensation variants. The special-variant audit is
  time-dependent and should not be used as a proxy for independent company
  coverage.
- The previous shorthand of "650 companies" is not justified: 650 was an
  instrument-code count, much of it special trading variants. Available
  historical rows do not include a verified issuer/company identifier, so
  distinct legal-company coverage remains unproven. Do not claim ~700
  independent companies from the instrument count.
- No arbitrary universe hard-stop threshold was added: the observed regular
  scoring universe is stable, and a threshold based on total yVal=300 rows
  would incorrectly reject a valid intraday scan because special variants
  are not part of regular-stock scoring.

### PR #108 latest validation
- Latest head: `3471458d2b23cd4869f0d3e894cb6b7955cd58cf`.
- Full PR regression run `50272630551` passed: compile succeeded and
  **328 tests passed in 20.20s**.
- This is deterministic code/test validation, not live TSETMC coverage proof.
- PR #108 remains draft/open/unmerged pending explicit user approval.


### PR #108 final identity-coverage hardening
- Added coverage metrics for recognized company-ID columns:
  `company_identity_rows_with_id` and `company_identity_coverage_pct`.
- A distinct-company total is now emitted only if one recognized identifier
  column covers every deduplicated instrument and there are no duplicate-code
  identity conflicts. Partial coverage is explicitly labeled
  `partial_identifier_coverage`; its company count remains null.
- Added regression test proving partial company-ID coverage is never
  misreported as a complete company total.
- Latest code/test revision `0cdc5a81e6e153262fc61a1fa8e847938cdda950`
  passed compile and **329 tests in 14.71s** (run `50272924767`).
- This latest result supersedes earlier 327/328-test results. The subsequent
  status-document update itself requires its own CI check; PR remains draft
  and unmerged.


### PR #108 null-like identifier sentinel hardening — 2026-12-18
- Hardened recognized company-ID validation so string sentinels
  `nan`, `none`, `null`, `<NA>`, and `NaT` are not counted as real IDs.
- Added regression test `test_null_like_company_identifier_sentinels_do_not_count_as_ids`:
  two real identifiers plus two null-like sentinels must produce 50% identifier
  coverage, a null distinct-company count, and
  `partial_identifier_coverage`.
- Latest code/test head: `c83e71e4be6beea301de2bf52ae380fc11bcedae`.
- PR regression run #50273706961 completed successfully:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/50273706961
  Python compilation passed; complete deterministic suite: **330 passed in
  14.93s**. This supersedes the earlier 329-test result for PR #108.
- This remains deterministic validation only. It does not prove a live
  TSETMC recovery, complete exchange coverage, or the number of independent
  listed companies. PR #108 remains draft/open/unmerged; do not merge without
  explicit user approval.
- Next: inspect the PR diff and current head metadata; then verify the next
  documentation-only CI checkpoint. On the next Tehran trading session,
  inspect a real main-branch MarketWatch run rather than dispatching a scan
  on a market holiday.


### PR #108 expanded sentinel regression — pending CI
- Follow-up test-only commit: `f8a83d02c29f95197f0b5d65607867fb3ce01096`.
- Expanded `test_null_like_company_identifier_sentinels_do_not_count_as_ids`
  to cover all five spellings handled by the code: `null`, `<NA>`,
  `NaN`, `None`, and `NaT`. With two real IDs among seven rows, expected
  coverage is 28.57%, and distinct-company count remains null.
- The previous head `c83e71e4be6beea301de2bf52ae380fc11bcedae` passed
  compile and 330 tests in run `50273706961`; that result does not cover this
  expanded test-only commit.
- The first run for the test-only commit (`50285318263`) was cancelled
  during dependency installation after a subsequent branch update; it did
  not reach compilation or tests.
- The latest branch-head regression run `50285387398` completed successfully:
  compile passed and **330 tests passed in 18.16s**. This run includes the
  expanded five-sentinel test and the current branch head at that checkpoint.
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/50285387398
- PR #108 remains open, draft, unmerged; the latest verified head at this
  checkpoint is `f072c324971c79833d48c1dd468a88fa39d70173`.
- This remains deterministic validation only. Live TSETMC recovery and
  full-market coverage remain separate unresolved validation tasks.
  Keep all PRs unmerged without explicit owner approval.


### PR #108 ticker sentinel normalization — pending latest-head CI
- Code commit `305070fbe45103432de5ca24cc6405770cc3102a` now applies the
  same null-like sentinel filter (`nan`, `none`, `null`, `<na>`, `nat`)
  to ticker/symbol identity counting and duplicate-field normalization.
  This prevents literal placeholder strings from inflating unique ticker counts.
- Test commit `95677f4bd2b1bab535de8b8cef9432db43baf6a4` adds a regression
  with one real ticker and five null-like placeholders; expected unique ticker
  count is one.
- The previous validated head `f072c324971c79833d48c1dd468a88fa39d70173`
  passed compile and 330 tests in run `50285387398`. That run predates these
  two latest commits and does not validate this new ticker test.
- No Actions run or commit status was returned yet for current head
  `95677f4bd2b1bab535de8b8cef9432db43baf6a4`; do not treat it as validated.
- PR #108 remains open/draft/unmerged. Recheck latest-head CI before further
  code edits or merge consideration. Main remains untouched.


### PR #108 ticker-placeholder audit — validated
- Latest code/test commits at this checkpoint:
  - `305070fbe45103432de5ca24cc6405770cc3102a`: shared null-like sentinel
    normalization for ticker/symbol identity and company identifiers.
  - `95677f4bd2b1bab535de8b8cef9432db43baf6a4`: regression test that
    excludes five placeholder ticker values from the unique-symbol count.
- PR regression run `50286713929` completed successfully. The job checked
  out GitHub's PR merge ref `b45238bc03e66747d16441336788313e0fecc9cf`,
  which includes the PR head at that time; Python compile passed and
  **331 tests passed in 17.26s**.
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/50286713929
- This validates deterministic code behavior only. It does not prove complete
  exchange coverage, live TSETMC recovery, or independent issuer count.
- PR #108 remains draft/open/unmerged. Main remains untouched.


### Main integration and live-run diagnosis — 2026-12-18
- Integrated PRs #109, #110, #111, #112, and #108 into main by squash merge.
  Main integration commits, in order: #109 `e935f52822f03e0b80728f28790bf0b11a9d3c9c`,
  #110 `f0d0742319fcdfd0072bd3cebcb215ab86db14e0`,
  #111 `b36007e8b51f6a52e888409de5050d973055a601`,
  #112 `7f6d15bc4718fac40faed12092729552ea289ced`,
  #108 `305b2d78bc2870af37a914d419d81fc8c1bcdeaa`.
- Final integrated-main regression run `50289828870` checked out exactly
  `305b2d78bc2870af37a914d419d81fc8c1bcdeaa`, Python compilation passed,
  and the complete deterministic suite passed: **338 tests in 11.81s**.
  This is code/test validation, not live-market proof.
- Scanner run `50289727539` (main at #109 merge commit) failed at the live
  MarketWatch stage. The workflow's explicit endpoint probe correctly reported
  both sources invalid: primary `cdn.tsetmc.com` ConnectTimeout (8s probe),
  mirror `cdn10.tsetmc.com` DNS NameResolutionError. The scanner then made
  its bounded retry policy: two direct attempts per host over two cycles;
  primary repeatedly timed out and mirror DNS resolution repeatedly failed.
  It failed closed with RuntimeError rather than using stale quotes.
- Resource telemetry before scanner start showed ~15.47 GB MemAvailable and
  87 GB free disk; therefore this run provides no evidence of RAM or disk
  exhaustion. The failure is attributable to source reachability from the
  GitHub runner, not to the scanner's ranking/indicator pipeline.
- The workflow uploaded a small diagnostic artifact (run `50289727539`,
  artifact ID `17222682750`); critical reports, universe validation,
  optional backtest and investor report were correctly skipped because the
  live scan did not succeed. The uploaded artifact is not a valid market report.
- Do not increase retries or timeouts further: the existing bounded retries
  already exhausted and DNS failure cannot be repaired by retrying. Do not
  add an unverified proxy or stale-data fallback. A third independent data
  source would require a separately verified schema, freshness, coverage,
  and reconciliation tests before it can be trusted.
- Current main at this checkpoint: `305b2d78bc2870af37a914d419d81fc8c1bcdeaa`.
  Workflow dispatch and the twice-daily Saturday–Wednesday schedule remain
  enabled; scanner timeout remains 30 minutes and job timeout 40 minutes.
- Remaining release blockers: successful live TSETMC MarketWatch retrieval;
  independent official-universe reconciliation for listed issuers; successful
  critical Persian report/PDF verification; and untouched future chronological
  holdout validation before enabling executable buy signals. Keep
  `entry_review_enabled=false` until the independent holdout passes.


### Third-source research — 2026-12-18
- Researched possible no-cost alternatives after the failed 2026-12-18 live
  MarketWatch run. The strongest candidate for a different network delivery
  path is BrsApi's free TSETMC-derived all-symbol endpoint:
  https://brsapi.ir/ (documented endpoint:
  https://Api.BrsApi.ir/Tsetmc/AllSymbols.php?key=...&type=1).
- Provider documentation claims live Tehran/IFB quotes and JSON fields
  including symbol, company name, ISIN, last-update time, last/closing prices,
  volume, value, and investor/order-book fields. The provider explicitly says
  it collects this data from TSETMC. Therefore it is **not an independent
  market-data authority**; at most it can be evaluated as an alternate
  transport/cache path when TSETMC CDN is unreachable from GitHub runners.
- Provider key is personal and non-transferable. Its published rules require
  a 300 ms minimum interval between sequential requests, default 300 requests
  per 5 minutes, per-service daily quotas visible in the account panel, and
  prohibit proxy/CORS-proxy use and some cloud-platform use cases. Do not
  embed the public demo key shown in docs, do not create an account on the
  user's behalf, and do not add a secret/key to the repository.
- Before any integration: obtain the user's own key through the provider's
  official page, confirm directly with provider support that a private
  GitHub Actions workflow for personal/internal scanner use is permitted,
  then test one bounded all-symbol request and validate schema, timestamp
  freshness, market coverage, symbol/ISIN identity, and reconciliation with
  TSETMC. If permission or freshness cannot be established, reject it.
- A separate official webgw.tse.ir gateway is documented as offering a
  market-wide cash watch, but community endpoint research reports it is
  reachable only from Iranian IPs and not from GitHub Actions. Treat that
  reachability claim as community evidence, not official SLA. Do not make it
  the runner fallback unless a real runner test proves access.
- The Tehran Stock Exchange has also announced a free historical-data portal
  with extraction limits (100-variable panels and up to 17 years in described
  examples). This may help historical research/universe reconciliation, but
  it is not established as a live MarketWatch API and does not solve the
  current real-time source outage.
- No third source has been integrated and no live scan was dispatched during
  this research. entry_review_enabled=false remains unchanged.
- Next action: validate the BrsApi permission/credential path with the user
  before using any key; independently continue static report/PDF validation
  and official listed-universe reconciliation without fabricating live data.


### Investor-report integrity gate — 2026-12-18
- PR #113 was merged to main as commit f5bd186637edd984aa1eea7260c80860f5079120:
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/113
- The optional investor-report job now reports success only if every selected
  candidate history is recovered, every expected chart is generated and PNG-
  validated, PDF card count matches candidates, and Persian font plus RTL
  shaping are available. Partial PDF/JSON artifacts are retained for diagnosis,
  but the job fails so an incomplete report cannot be published as latest.
  The PDF explicitly states when a symbol chart is missing.
- PR Regression Tests run 50306468051 on the PR head: compile passed and
  341 tests passed in 20.63 seconds. Post-merge regression run 50306696505:
  compile passed and 341 tests passed in 14.36 seconds.
- The merge triggered scanner run 50306696346 (push event). Its TSETMC
  primary/mirror preflight completed successfully and metadata-cache restore
  succeeded; the full scanner step was still running at this checkpoint.
  Do not claim a live scan/report success until that run completes and its
  artifacts and freshness checks are inspected.
- The core scan, live fail-closed policy, scoring/ranking, and
  entry_review_enabled=false were not changed by PR #113.


### Live-run postmortem and PDF rendering test — 2026-12-18
- Scanner run 50306696346 completed with failure at `Run market scanner with RAM and disk telemetry`.
  The workflow preflight was marked step-success because its failure is intentionally
  warning-only; its explicit diagnostics show primary CDN ConnectTimeout and mirror
  DNS NameResolutionError. The scanner then independently exhausted its bounded
  MarketWatch attempts and raised RuntimeError. This is a source-reachability failure,
  not a memory/disk failure. Telemetry showed about 14.8 GB MemAvailable and 89 GB
  free disk at start, with no meaningful pressure before the fetch failed.
- Downloaded and inspected artifact 17231491938. It contains only the metadata cache,
  `operations/runtime_telemetry.log`, and `scan_progress.json`; progress stopped at
  `market_watch_start`. No live prices, rankings, charts, or investor PDF were produced.
  The metadata cache snapshot itself is dated 2026-12-16 and contains instrument
  metadata only; it is not used as a substitute for live quote data.
- Added two real-render smoke tests to the existing `tests/test_investor_pdf.py` in
  PR #114. Unlike the prior report-job tests, these call ReportLab directly and check
  a generated PDF, Persian font/RTL support, chart embedding, and graceful rendering
  when a chart is missing. PR Regression run 50309061603 was queued; do not merge
  until the complete test suite confirms the real render path.
- The workflow currently performs a separate MarketWatch preflight and then the
  scanner repeats its own bounded source checks. This adds a small duplicate network
  cost but preserves useful early diagnostics; no retry budget was expanded.
- Core scanner remains fail-closed. No fallback to stale prices, no third provider
  integration, and no activation of `entry_review_enabled` were made.


### Real PDF render tests and workflow efficiency — 2026-12-18
- PR #114 was merged as 11ca9943c00af6459c46ca95984d239e9e71e29d:
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/114
  It adds real ReportLab PDF rendering smoke tests to the existing PDF test
  module. The tests verify an actual PDF file, Persian font plus RTL shaping,
  embedding an existing chart, and graceful PDF generation when a chart is
  missing. PR Regression run 50309061603 passed compile and all 343 tests in
  17.90 seconds (up from 341).
- PR #115 is open for review and has removed the redundant workflow-level
  TSETMC MarketWatch preflight. The scanner already runs bounded source checks
  itself and emits the definitive diagnostics, so the extra workflow probe
  duplicated requests and displayed a green step even when both sources failed.
  This workflow-only change does not change scanner retries or fail-closed rules.
  PR Regression run 50309319553 was queued; wait for its result before merging.
- Latest confirmed live scan remains run 50306696346: MarketWatch unavailable
  from the GitHub runner (primary connect timeout, mirror DNS resolution error).
  Artifact 17231491938 was inspected; it contains no live quotes or reports.
- No real-market scan, investor PDF, or candidate list has yet been validated.
  The 343 passing tests validate code paths only, not TSETMC live reachability.


### Duplicate-preflight removal merged — 2026-12-18
- PR #115 was merged to main as efebe6a9ffc6260264cd147ad8d9f610221c079a:
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/115
- It removes the separate workflow-level TSETMC connectivity probe. The scanner
  itself remains the single owner of bounded primary/mirror attempts and emits
  definitive diagnostics. This avoids duplicate requests and removes the
  warning-only preflight step that was green even when both endpoints were down.
- PR regression run 50309319553 passed compile and all 343 tests in 20.72 seconds.
- Merge triggered main scan run 50309514710 and regression run 50309514737.
  The regression run passed compile and all 343 tests in 14.68 seconds.
  The main scan was still running at this checkpoint; inspect its final logs,
  artifacts, and report freshness before declaring any live scan successful.
- No new MarketWatch fallback, no extra retries, and no stale-price substitution
  were introduced. `entry_review_enabled=false` remains in force.


### Post-merge live run after preflight removal — 2026-12-18
- Main workflow run 50309514710 completed with MarketWatch failure after the
  redundant preflight was removed. Its scanner diagnostics independently show
  the same primary CDN ConnectTimeout and mirror DNS NameResolutionError.
  The scanner exhausted the existing two bounded cycles and failed closed.
- The run artifact 17230774304 was downloaded and inspected. It contains only
  `scan_progress.json`, metadata cache, and runtime telemetry; progress stopped
  at `market_watch_start`. No live prices, rankings, charts, or PDF exist.
- Runner telemetry: approximately 14.9 GB MemAvailable and 86 GB disk free;
  resource exhaustion is not a plausible cause of this failure.
- Removing the preflight did not change the root failure; it did remove duplicate
  requests and saved roughly one primary connect-timeout window per run.
- Regression run 50309514737 on the merged workflow commit passed compile and
  all 343 tests in 14.68 seconds.
- Next blocking decision: a permitted alternate transport/provider is needed
  if GitHub-hosted runners cannot reach TSETMC. BrsApi remains an unintegrated,
  TSETMC-derived transport candidate only; it needs the user's own key and
  provider confirmation that GitHub Actions use is allowed. No credential has
  been requested or stored, and no unverified fallback has been enabled.


### Alternate route diagnostics from GitHub-hosted runner — 2026-12-18
- PR #116 merged as 495ddacd0333a3d40683098eecd8774475221ed9:
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/116
- New isolated workflow `.github/workflows/source-diagnostics.yml` probes five
  public routes without credentials or publishing scanner output: TSETMC primary
  CDN MarketWatch, TSETMC mirror MarketWatch, legacy `old.tsetmc.com` MarketWatch,
  official `webgw.tse.ir` MarketWatch, and BrsApi host (without an API key).
- Diagnostic run 50310405071 completed successfully. Results from the actual
  GitHub-hosted ubuntu-latest runner:
  * `cdn.tsetmc.com`: URL timeout after 36.34 seconds.
  * `cdn10.tsetmc.com`: DNS NameResolutionError after 0.319 seconds.
  * `old.tsetmc.com`: URL timeout after 24.337 seconds.
  * `webgw.tse.ir`: URL timeout after 14.807 seconds.
  * `api.brsapi.ir`: host reachable; returned HTTP 400 without a key (expected
    unauthenticated request rejection; this does not prove authenticated API
    access or data validity).
- PR Regression run 50310405190 passed compile and all 343 deterministic tests
  in 11.22 seconds.
- BrsApi public docs describe `AllSymbols.php?key=...&type=1` as a bulk live
  feed for shares, ETFs and rights, with fields including `time`, `l18`, `l30`,
  `isin`, `id`, `pc`, `pl`, `py`, `pf`, `pmin`, `pmax`, volume/value, investor
  flows, and five-level order book. Its sample mixes equities and funds and
  does not expose a documented `yVal`; any adapter must map exact `id` to the
  scanner's verified instrument metadata and reject unknown IDs.
- BrsApi's terms require a personal, non-transferable key; default limits are
  300 requests per 5 minutes, at least 300ms between consecutive requests, and
  20 requests/second per IP. The terms prohibit proxy services and name some
  cloud platforms as disallowed; GitHub Actions is not explicitly named.
  Obtain provider confirmation that GitHub Actions use is permitted before
  asking the user to create/store a key. Never use the example key shown in
  public documentation. See provider terms and API guide.
- No alternate source is integrated. BrsApi is TSETMC-derived and can only be
  evaluated as a transport fallback, not an independent price confirmation.
  No stale quote fallback; core scanner still fails closed and
  `entry_review_enabled=false` remains unchanged.


### BrsApi policy clarification and integration gate — 2026-12-18
- Rechecked the provider's own API landing page and key-request/terms page
  directly. The provider explicitly says its live TSETMC feed is collected from
  TSETMC; therefore BrsApi is a transport/cache intermediary, not an independent
  quote source or independent validation source.
- Official API guide says `type=1` contains shares in TSE/IFB, ETF funds,
  and subscription rights. It does not establish a scanner-ready stock-only
  universe. The returned `time` field is only a clock time (HH:MM:SS), with no
  per-row calendar date in the documented schema. Current-session freshness
  must therefore be independently established before accepting any quote.
- Official sample endpoint is a large JSON array; examples include ordinary
  shares, equity funds, fixed-income funds and gold funds. Rows expose `id`,
  `isin`, `l18`, `l30`, `pc`, `pl`, `py`, `pf`, volume/value and order-book
  fields, but no documented `yVal`. Use exact ID/ISIN crosswalk against the
  verified scanner metadata and reject unresolved or ambiguous rows.
- Official terms page expressly prohibits API proxy/CORS-proxy/third-party
  intermediary services that hide the user's actual IP; prohibits use of free
  APIs in Google Sheets, Cloudflare Workers, Supabase and similar platforms;
  limits a standard key to 300 requests per five minutes and at least 300ms
  between request starts; and makes keys personal/non-transferable. The terms
  do not explicitly name GitHub Actions. Direct GitHub-hosted runner requests
  are not a proxy in our proposed design, but provider confirmation is still
  required because the cloud-hosting clause is broad/ambiguous.
- The provider's public docs display an example key in the URL. It is a
  documentation example and must never be copied into scanner code or used for
  testing. No key was accessed, copied, stored, or requested.
- Before integration, ask provider support in writing whether a personal free
  key may be used directly from a public GitHub Actions workflow, whether the
  key may be stored as an encrypted GitHub Actions Secret, and whether the
  user's intended low-frequency scanner schedule is within the free quota.
  If permission is not explicit, do not integrate. If allowed, request one
  AllSymbols snapshot per scan, no per-symbol polling, respect 300ms spacing,
  and validate response shape, identity, freshness, price semantics and
  coverage before any fallback can be enabled.
- GitHub documents that standard hosted runners have public internet access by
  default, but outbound network policy and IP assignment can vary; eligible
  Linux runners can use multi-cloud compute pools. Do not treat successful
  access to one external host as proof all Iranian endpoints should be reachable.
- Current integration gate remains closed: no key, no provider permission,
  no alternate adapter in production, no stale-price substitution, and
  `entry_review_enabled=false`.


### Workflow decoupling and repository state recheck — 2026-12-18
- Rechecked the current default branch through GitHub: latest main commit is
  `548cd78677faf2fd242464849ce78c9a73f065c9` (BrsApi policy clarification).
- Re-read `.github/workflows/main.yml`: manual `workflow_dispatch` remains
  enabled; the Saturday–Wednesday UTC schedules map to 11:00 and 12:45 Tehran;
  concurrency prevents overlapping scans; scanner step timeout is 30 minutes
  and job timeout is 40 minutes. No schedule or runtime settings were changed.
- Rechecked PR #1: it remains open and unmerged, preserving the earlier
  explicit user instruction. No action was taken on it.
- Inspected the latest main live-scan job logs for run 50309514710. It failed
  only at MarketWatch retrieval after bounded primary CDN connection timeouts
  and mirror DNS failures. The deterministic regression run 50310405190
  completed successfully with 343 tests.
- Identified a workflow coupling: `universe-validation` has
  `needs: scan` and runs only when `needs.scan.result == 'success'`. Thus a
  TSETMC live transport outage also suppresses the technical-score validation
  job, even though its historical analysis is conceptually separable from the
  live MarketWatch snapshot. This is a process limitation, not evidence of
  incorrect scores. Future work should evaluate a safe, immutable, point-in-time
  input artifact for validation and avoid substituting the metadata cache or
  stale quotes as current data.
- No code, scanner behavior, schedule, data-source list, report publication,
  or entry-review gate was changed in this checkpoint. The BrsApi permission
  gate remains closed; no key is present. `entry_review_enabled=false` remains.
- Next technical task: inspect the provenance and retention of archived
  point-in-time universe snapshots and design an independent validation job
  that consumes only a verified historical snapshot plus explicitly dated
  price history, with clear survivorship-bias and freshness disclosures.


### Point-in-time universe archive provenance audit — 2026-12-18
- PR #117 was merged after its deterministic regression run completed
  successfully (run 50314400111); merge commit:
  `36ed16e2080b7a4ad88c5793ac8dad575de762b1`.
- Inspected the production snapshot writer in `data/universe_snapshot.py`
  and the archive-publishing step in `.github/workflows/main.yml`. On a
  successful after-close scan, it combines regular common-stock rows with
  special-market variants, deduplicates by exact `ins_code`, and records
  `snapshot_run_id`, UTC capture timestamp, Tehran session date, and capture
  type in each CSV row. The annual release is named
  `universe-history-YYYY`; this archive is separate from the live report.
- Verified the actual GitHub Release `universe-history-2026`: it currently
  contains 9 uploaded CSV snapshots, created between 2026-12-12 and
  2026-12-15. File sizes range from 191,998 to 218,476 bytes. This proves the
  archive mechanism is active, but the observed sample covers only four
  calendar dates and is not yet a sufficient multi-month point-in-time
  universe for robust out-of-sample validation.
- Inspected `run_universe_validation.py`: it currently reads the latest
  successful scan's `regular_common_stocks.csv`, then calls
  `get_daily_history(ins_code)` for each constituent. It also calls the live
  corporate-action event endpoints and a live MarketWatch market-filter audit.
  The historical OHLCV endpoint is
  `ClosingPrice/GetClosingPriceDailyList/{insCode}/0` on the TSETMC CDN.
  The validation job therefore still has live network dependencies even
  though the constituent snapshot itself is an artifact.
- Important limitation: simply removing `needs: scan` or feeding the latest
  archived CSV to the current script would not create a truly independent,
  survivorship-safe backtest. The current script scores each currently selected
  instrument across its historical price series; it does not yet select
  constituents by each historical signal date. A dated snapshot is not a
  substitute for dated OHLCV, and current TSETMC daily-history retrieval is
  still required. No stale cache or historical snapshot may be used as live
  quotes.
- Safe next phase: allow the daily archive to accumulate over a meaningful
  period; implement a dedicated point-in-time validator that reads a chosen
  immutable snapshot (or a series of dated snapshots), checks its embedded
  capture metadata and exact instrument identities, and joins only price bars
  available on/before each signal date plus forward outcome bars. Corporate
  action adjustments must be time-bounded and auditable. Keep this validator
  informational until chronological outer holdout passes independently.
- No production code, live scanner behavior, schedule, data-source list,
  trading gate, or report publication behavior was changed in this audit.
  `entry_review_enabled=false` remains unchanged.


### Universe snapshot metadata field-name correction — 2026-12-18
- Follow-up source inspection of `data/universe_snapshot.py` found that the
  CSV column names are exactly `snapshot_run_id`,
  `snapshot_created_at_utc`, `snapshot_session_date_tehran`,
  `snapshot_year_tehran`, and `snapshot_capture_type`. The previous archive
  provenance note described these fields conceptually but used shortened names
  for the UTC timestamp and Tehran session date. This entry records the exact
  schema names to prevent a future loader from depending on nonexistent columns.
- The snapshot builder also documents `ins_code` as an instrument identity,
  not a company identity; ticker and verified company counts are separate.
  Conflicting duplicate identity metadata is explicitly audited before
  first-row precedence is applied.
- The snapshot CSV's capture type distinguishes scheduled after-close,
  manual dispatch, push-triggered, and other event types. Any future
  point-in-time research loader must reject or separately classify snapshots
  that are not verified scheduled after-close captures.
- No code or runtime behavior changed. PR #118's documentation-only change
  passed compile and the complete deterministic test suite before merge.


### Historical corporate-action adjustment look-ahead audit — 2026-12-18
- Source inspection found a temporal leakage risk in the current technical
  universe validation path. `run_universe_validation.py` fetches the present-day
  bulk corporate-action event bundle, applies all accepted event ratios to the
  historical price series, and then calculates indicators across that adjusted
  series before scoring every historical signal date.
- `data/historical_analysis.py::apply_inferred_price_adjustments` applies each
  event ratio to bars preceding its effective date. It does not currently accept
  an as-of date. Therefore a corporate action that occurred after a historical
  signal date can rescale bars used by that earlier signal's indicators. The
  same adjusted series is also used to measure forward outcomes.
- The current score loop is causal with respect to row access (the scorer sees
  one indicator row at a time), but this does not by itself guarantee temporal
  causality of the upstream adjustment inputs. Existing tests verify adjustment
  mechanics and causal row scoring separately; they do not test event-knowledge
  cutoffs at each signal date.
- This is a research-validity risk, not evidence that every reported score is
  wrong. Do not approve entry-review eligibility or describe the validation as
  fully point-in-time until it is resolved.
- Required design before implementation: maintain separate predictor and
  realized-outcome price paths; predictor adjustments may use only events known
  on/before each signal date, while outcome accounting may include realized
  events through the exit date. Preserve explicit unverified labels, avoid
  double-counting event feeds/reference breaks, and add tests proving that a
  future event cannot change any earlier signal's predictor features or score.
  Benchmark runtime on the full universe before enabling it in scheduled jobs.
- No production code, report, scan workflow, data source, or trading gate was
  changed by this audit. `entry_review_enabled=false` remains unchanged.


## Continuity checkpoint — 2026-12-19 (technical-score reliability and live-run recheck)

### Verified repository state
- Default branch is `main`; repository is public.
- Verified main HEAD: `f73e4496c283e5c3ccfe487cbeed0a0027a9e781`
  (`feat: audit archived point-in-time universe readiness`, PR #128).
- The latest default-branch deterministic regression run inspected here is
  run `50322041791`:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/50322041791
  It completed successfully: compile passed and **359 tests passed in 18.17s**.
- This is a deterministic test result only; it is not a successful live scan.
- Latest inspected full scanner run remains `50309514710`:
  https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/50309514710
  The scanner failed closed at MarketWatch retrieval after two bounded cycles:
  primary `cdn.tsetmc.com` connection timeouts and mirror
  `cdn10.tsetmc.com` DNS resolution failures. The artifact
  `17230774304` contains only progress/metadata/runtime diagnostics; it has
  no live prices, rankings, charts or investor PDF. The independent
  `universe-validation` job was skipped because it still depends on scan
  success.
- Resource telemetry from the failed run showed ample memory and disk; the
  observed blocker is network reachability from the GitHub-hosted runner, not
  demonstrated RAM/disk exhaustion.
- Do not use cached MarketWatch metadata or stale prices as current quotes.
  The BrsApi integration gate remains closed pending written provider
  permission for direct GitHub Actions use and the user's own key. No key is
  stored or requested. No paid provider is approved.

### Technical score work already integrated on main
- PR #123 merged: corrected directional ADX/DI grading and bounded pullback
  input.
- PR #124 merged: prevents future corporate actions from leaking into
  historical predictor scores; validation now uses separate as-of predictor
  and realized-outcome paths, with source-reported adjustments still marked
  unverified.
- PR #125 merged: score coverage is based on actual available components;
  insufficient core-family coverage fails closed.
- PR #127 merged: technical evidence coverage is disclosed in investor
  reports and PDF cards.
- PR #128 merged: audits archived point-in-time universe snapshot provenance
  and date sufficiency.
- Current technical scorer uses four evidence families with weights:
  trend 40, momentum 25, participation 15, trend strength 20. It requires
  at least 70 weighted coverage points and at least 40% component coverage
  in each core family (trend, momentum, participation) before producing a
  usable score. Missing components are not treated as bearish evidence.
- The separate `signal_quality_score` is a heuristic combining score,
  coverage and family confluence; it is explicitly labelled
  `uncalibrated_not_probability`. Do not describe it as a probability or
  empirically calibrated confidence.
- The composite six-pillar score remains provisional. Its weights must not be
  changed based on the current small/biased sample.

### Point-in-time validation limitations
- The archive audit is a readiness check, not a point-in-time backtest.
  The last directly inspected archive inventory contained 9 snapshots across
  only 4 distinct dates (2026-12-12 through 2026-12-15), insufficient for
  multi-month point-in-time universe reconstruction.
- The latest run `50322041791` only ran deterministic tests; it did not
  produce a new archive audit or validation artifact.
- The current validation still needs a sufficiently dense sequence of verified
  after-close snapshots and historical price bars. Current-universe historical
  scoring alone remains survivorship-biased.
- PR #101 (nested training-only validation) was closed unmerged; do not assume
  that feature is on main. Recheck current code before reimplementing it.
- Earlier holdout diagnostics recorded negative same-date cross-sectional
  associations for technical and composite scores. Those results are not a
  reliable basis for changing weights, and no new clean point-in-time holdout
  has been established here.

### Branch and pull-request safety
- PR #1 remains open, draft and unmerged:
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/1
  Preserve this state.
- The old `feature/final-audit-integration` branch is **diverged** from main
  (106 commits ahead and 233 behind at this check). Do not merge or rebase it
  wholesale; review individual changes against current main first.
- PRs #4 (trade-volume shortlist audit), #44 (fixed 15-fund universe) and
  #45 (multi-horizon rankings) are closed unmerged. Their changes are not
  assumed to be integrated. Recheck whether later commits superseded any of
  them before restarting those tasks.
- Do not merge experimental PRs without explicit user approval.

### Next actions — ordered
1. Keep the scanner's manual dispatch and existing schedule; preserve the
   30-minute scanner-step limit and no-overlap concurrency. Do not start
   repeated live scans while the same MarketWatch route remains unreachable.
2. Resolve the free/authorized data-transport blocker without stale data:
   obtain explicit provider confirmation before any BrsApi use, or identify
   another genuinely permitted no-cost route. If no permitted route is
   available, report the live scan as blocked rather than fabricate output.
3. Continue score-reliability work without changing weights: verify the
   current as-of predictor implementation with tests; inspect whether nested
   training-only validation exists on main; then design a true point-in-time
   universe reconstruction using dated snapshots and date-correct price
   history. Archive sufficiency must pass before any performance claim.
4. Once a valid historical dataset exists, evaluate each score horizon using
   chronological train/validation/test partitions, exit-date embargo,
   same-date cross-sectional rank metrics, top-minus-bottom spreads,
   turnover/liquidity and realistic cost sensitivity. Keep probability
   calibration separate and require a distinct reliability/calibration study.
5. Revisit the unmerged fund-universe, horizon-ranking and trade-volume
   branches only after inspecting their diffs against current main. Keep
   canceled/block trade work lightweight as the user requested.
6. Do not enable entry review. `entry_review_enabled=false` remains the
   governing state until clean validation supports further review; even a
   research-ranking gate pass is not proof of profitability.

This checkpoint records the verified state as of 2026-12-19. It does not claim
that a live scan, point-in-time backtest, probability calibration, or trading
strategy has passed.


### Follow-up check — Ichimoku cloud fields
- Rechecked `data/indicators.py` on main at blob
  `5bc545711ebfb78b514de2cbfa0a9423d0601692`: both
  `ICHIMOKU_CLOUD_A_NOW` and `ICHIMOKU_CLOUD_B_NOW` are explicitly
  generated (lines 110–111), alongside Tenkan/Kijun and shifted Senkou spans.
  `data/scoring.py` consumes these current-cloud fields, and
  `test_scoring.py` includes them in its bullish fixture and missing-cloud
  coverage test. Thus the old source-level uncertainty about whether these
  columns exist is resolved on current main. Live report presence remains
  unverified because the latest full scan failed before MarketWatch data
  retrieval; do not claim a fresh production-output verification.


## Continuation checkpoint — 2026-12-22

### Live scan retry result
- Rechecked run `50309514710`, attempt 2, job `155688251668`. It completed with failure at `Run market scanner with RAM and disk telemetry`.
- The primary `cdn.tsetmc.com` MarketWatch endpoint timed out on both bounded cycles. The `cdn10.tsetmc.com` mirror failed DNS resolution on both cycles.
- Dependency installation succeeded. Critical report validation, backtest dispatch and investor-report dispatch were skipped because the core scan failed. The small operations/report artifact uploaded, but it is not a ranked live report and contains no valid current-price output.
- Do not reuse its metadata cache or any old quote as a live price. No live buy-ready symbols can be issued from this run.
- This retry used older commit `efebe6a9ffc6260264cd147ad8d9f610221c079a`, not current main.

### After-close schedule PR #130 follow-up
- PR #130 remains draft/open/unmerged. Its initial deterministic test failed because `tests/test_universe_archive_workflow.py` still asserted the old `15 9 * * 0-3,6` schedule.
- Updated that test to assert the new `0 10 * * 0-3,6` schedule and reject the old schedule.
- Found a second, more important stale constant: `data/universe_snapshot.py::AFTER_CLOSE_CRON` still contained the old UTC cron. Updated it to `0 10 * * 0-3,6` and updated the UTC year-boundary provenance fixture in `tests/test_universe_snapshot.py`.
- PR #130 now changes four files: workflow schedule/guards, snapshot provenance constant, workflow guard test, and snapshot provenance test. It is four commits ahead of main and has no main-branch changes behind it at this check.
- Latest PR regression run `51006200223` for head `feb8e72c6d00f65ad021bda87f0d308cc1373e22` was queued at the time of this checkpoint. Do not call PR #130 validated until this run completes successfully.
- PR #129's documentation-only regression check passed. Neither PR has been merged; do not merge without explicit user approval.

### Technical-score validation recheck
- Current main includes nested training-only validation in `data/backtest_validation.py`: outer chronological test is separated, inner fit/validation is formed only within outer training, and exit-date embargo is audited. The test `test_nested_validation_uses_only_outer_training_period_with_embargo` exists and checks the partition boundaries.
- The current-universe validation script still explicitly documents shortlist/survivorship bias and still depends on TSETMC historical bars/corporate-action endpoints and a live market-filter audit. This is not a full point-in-time, all-market backtest.
- Current scorer weights and fail-closed coverage thresholds remain unchanged. Signal quality remains an uncalibrated heuristic, not a probability. `entry_review_enabled=false` remains mandatory.

### Open priorities
1. Resolve a permitted no-cost live-data transport route; do not add BrsApi or another provider without written authorization and user approval.
2. Run the current `main` workflow manually when possible; the available GitHub actions connector has no workflow-dispatch action, and the failed retry was against an older commit.
3. Wait for PR #130 regression run `51006200223`; fix only any remaining exact failure and leave it unmerged.
4. Keep building a sufficiently dense, verified after-close archive and then implement true date-by-date constituent reconstruction and chronological out-of-sample validation.
5. Audit full TSE/IFB/base-market universe coverage, selected funds and investor-ready PDF/report only after live data transport is reliable.
6. Preserve manual `workflow_dispatch`, non-overlap concurrency, 30-minute scanner-step limit, no-cost constraint, separate Apall project, and no fabricated live prices.


### Additional no-cost source research lead — 2026-12-22 (unverified)
- Public third-party endpoint inventories report a separate `webgw.tse.ir` gateway used by the official `tse.ir` website, with market-watch endpoints for cash shares, ETFs, futures, options and debt, plus per-ISIN live and daily-history endpoints. The same inventory reports a legacy Excel market-watch route on `old.tsetmc.com`.
- References inspected:
  - `https://github.com/msmahdinejad/iran-bourse-mcp/blob/main/docs/DATA_SOURCES.md` (states observations were made 2–5 November 2026; reports gateway market-watch fallback coverage around 582 shares).
  - `https://github.com/BabakEslami/tse-market-data/blob/main/ENDPOINTS.md` (third-party endpoint inventory; reports webgw Cash/ETF endpoints and legacy Excel route, with sample counts from its own tests).
- These are third-party observations, not an official API contract or a fresh successful request from our GitHub runner. The browser research tool could not directly fetch the endpoints. No endpoint has been integrated or accepted as a production source.
- Safe next experiment: a bounded, non-production connectivity/schema probe against the official website gateway, if reachable from GitHub Actions, then verify server/session freshness, ISIN identity, cash-vs-fund classification, all market segments, price semantics, row counts, and reconciliation against TSETMC. Require multiple symbols and multiple sessions before any adapter can become a live fallback. Never map by ticker alone, never accept a partial/empty market feed as complete, and never mix a cached snapshot into live prices.
- This is a promising free-source investigation only; no change to main or production data-source policy was made. BrsApi remains gated by written provider permission and user approval.


### Continuation checkpoint — 2026-12-22 (follow-up)
- PR #130's latest regression run `51006200223` completed successfully. Its log confirms Python compile success and `359 passed in 16.77s`. PR #130 remains draft/open/unmerged; its body now records the complete scope and validation.
- PR #129's latest documentation-branch regression run `51006385247` also completed successfully.
- Reviewed the full PR #130 diff: all three workflow references (cron entry, archive upload guard, validation guard) now use `0 10 * * 0-3,6`; `data.universe_snapshot.AFTER_CLOSE_CRON` and its year-boundary fixture use the same value. The 07:30 UTC (11:00 Tehran) intraday run is unchanged. The scanner step remains capped at 30 minutes; the enclosing job timeout is 40 minutes.
- No merge was performed. Main remains at `f73e4496c283e5c3ccfe487cbeed0a0027a9e781`.

### Data-source gateway research — refined assessment
- The public endpoint inventory in `BabakEslami/tse-market-data` describes `webgw.tse.ir` as the official TSE website gateway and documents market-watch, per-ISIN live quote/order-book, and daily history endpoints. However, the same inventory explicitly says this gateway is accessible only from Iranian IPs, while GitHub Actions access was observed for `cdn.tsetmc.com` (and BrsApi, which remains prohibited absent written authorization/user approval). Therefore webgw is not a promising direct GitHub-hosted-runner fallback unless this restriction is disproved by a safe connectivity probe.
- The independent `iran-bourse-mcp` source inventory likewise reports webgw as a fallback/enrichment source covering about 582 shares, while the TSETMC feed covers about 3,700 mixed instruments. This does not establish that webgw alone covers the user's required full stock universe.
- The endpoint inventory documents a legacy `old.tsetmc.com/tsev2/excel/MarketWatchPlus.aspx?d=0` feed with about 3,133 rows including shares, funds, options and debt, but it lacks `InsCode`, ISIN, and industry identifiers. It cannot safely be adopted as the scanner's master universe without robust one-to-one identity reconciliation and market/type classification; ticker-only matching is not acceptable.
- Sources reviewed on 2026-12-22:
  - `https://github.com/BabakEslami/tse-market-data/blob/main/ENDPOINTS.md`, especially its webgw and legacy-market-watch sections.
  - `https://github.com/msmahdinejad/iran-bourse-mcp/blob/main/docs/DATA_SOURCES.md`.
- These are independent third-party technical observations, not an official API contract and not a successful request from our runner. No adapter or production source was changed.
- Next sensible test, only if needed: one bounded read-only request per candidate endpoint from a GitHub-hosted runner, logging only HTTP status, content type, byte count, parse/schema summary, server timestamp and row count; never dump full market payloads to logs. Treat webgw's reported Iranian-IP restriction as a likely blocker. For the legacy Excel feed, require exact reconciliation to current TSETMC instrument IDs and full universe coverage before considering use.

### New low-priority maintenance note
- PR #130 regression logs warn that `actions/checkout@v4` and `actions/setup-python@v5` are being forced to Node.js 24 because Node.js 20 is deprecated. This did not fail the test. Track migration to newer supported action major versions separately after verifying compatibility; do not combine it with the schedule fix.


### TSETMC request-header hardening — 2026-12-22
- Created draft PR #131: `fix/tsetmc-browser-headers-20261222`.
- Updated the shared TSETMC session headers from a minimal `Mozilla/5.0` to a browser-like User-Agent plus Accept, Accept-Language, Referer and Origin. Existing `Accept-Encoding: identity` remains unchanged.
- Added `tests/test_market_data_headers.py` to guard this request-header contract.
- PR regression run `51007269886` passed: compile success and `360 passed in 13.61s`.
- PR #131 remains draft/open/unmerged. This change may help if a source rejects requests at the HTTP/WAF layer, but it cannot solve DNS resolution or TCP connect timeouts and cannot bypass an Iranian-IP restriction. No live-feed recovery is claimed.
- The main MarketWatch fetcher still fails closed if both current hosts are unavailable; no stale quote substitution was introduced.


## 2026-12-22 continuation — MarketWatch coverage and classification audit

- PR #129 documentation regression run `51007493675`: SUCCESS; compile passed and complete deterministic suite passed (359 tests).
- PR #132 opened as draft: https://github.com/smjamasebi-png/tehran-stock-scanner/pull/132. It adds a diagnostic-only raw MarketWatch cross-tab by `flow` and `yVal`, exact `ins_code` duplicate/missing identity counts, JSON/CSV artifacts, and required-report validation. Regression run `51008193189`: SUCCESS; compile passed and **362 tests passed in 12.39s**.
- PR #132 does not change source parameters, stock inclusion, classification, scoring, or trade decisions. It labels the result as observed coverage, not proof of complete exchange universe.
- Classification review: `flow=4` (base market) is distinct from `cgrValCot` (board/group code). Preserve both independently. Do not treat all suffix-3 rows as regular shares. Keep unresolved suffix-3 rows visible and excluded from regular scoring until exact instrument metadata establishes their subtype. F3 examples support compensation-market handling for specific suffix-3 rows; do not infer that every F3 or suffix-3 record is an ordinary stock.
- Current main still has no new live scan result. Last verified live attempt failed on TSETMC CDN timeout and mirror DNS resolution; no current ranking/PDF exists. Connector does not expose workflow_dispatch; do not claim a dispatch occurred.
- Open PRs #129, #130, #131, #132 remain draft/unmerged. No PR was merged. Main remains unchanged.
- Next: inspect PR #132 validation status after any changes; when a live scan can be triggered on main, read its flow/yVal cross-tab and reconcile with exchange universe by exact insCode. Do not widen inclusion or alter scoring weights based only on a target count.


## Superseding repository checkpoint — 2026-12-24

This section supersedes earlier statements in this file that PRs #130, #131 and
#132 were still draft/unmerged or that main had not changed. Those statements
were historically accurate when written, but are no longer current.

### Changes merged to main with explicit user authorization
- PR #130 merged by squash as commit
  `03e7f315a466646b02b334370c7eb81e783757f2`.
  The after-close snapshot schedule is now 10:00 UTC (13:30 Tehran);
  the 11:00 Tehran intraday scan remains unchanged.
- PR #131 merged by squash as commit
  `754b6b4713afa2d2467a852cfd73e93152eb03d6`.
  Browser-compatible TSETMC request headers are now on main. This is
  HTTP/WAF compatibility hardening only; it does not resolve DNS/TCP or
  geographic network restrictions.
- PR #132 merged by squash as commit
  `f0e329ba444418044afd2fa6874a2a77fc7ee440`.
  The scanner now records raw MarketWatch coverage by flow and yVal,
  including exact ins_code missing/duplicate diagnostics. The report
  explicitly does not certify complete exchange coverage.
- All three PR regression workflows passed before merge:
  #130 run 51006200223 (359 tests),
  #131 run 51007269886 (360 tests),
  #132 run 51008193189 (362 tests).
  These are deterministic regression checks, not live market scans.

### Live execution and remaining work
- No new live scan has been dispatched from this connector. Do not claim
  current quotes, rankings or PDF output from these merges.
- Main's latest confirmed state after these merges includes all three commits
  above. A fresh live workflow run is still required to obtain
  `marketwatch_universe_coverage.json` and compare the raw yVal=300
  population with the regular/special instrument outputs by exact ins_code.
- PR #129 remains a documentation-only draft and unmerged. Its earlier
  statements are retained as historical checkpoints; this section is the
  current correction. Before merging PR #129, recheck branch freshness and
  regression status.
- Continue to preserve fail-closed classification, no stale quote fallback,
  no paid data source, no BrsApi without written authorization and user
  approval, 30-minute scanner-step timeout, manual workflow_dispatch, and
  separate Apall project.


## Continuity checkpoint — 2026-12-24 (winner technical-feature research)

### Verified repository state
- PR #129 (documentation-only continuity checkpoint) was merged after its
  deterministic regression run completed successfully:
  - PR: https://github.com/smjamasebi-png/tehran-stock-scanner/pull/129
  - Tested commit: `fee236172b98306ef50d959026d8359cf9cce97f`
  - Workflow run: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/51505779885
  - Result: success.
  - Merge commit on main: `033d8acaa40de5120ba1b45950db8fda98826c49`
- The previous main regression run `51505725714` was successful. The PR #129
  merge itself was documentation-only; no live scanner was run by this merge.
- PR #133 is open as a draft and is intentionally not merged:
  https://github.com/smjamasebi-png/tehran-stock-scanner/pull/133
- PR #133 branch: `research/winner-technical-features`.
- PR #133 tested head at first CI run:
  `40ab02938f76a17927944d3ddfae39b23eb1eea5`.
- PR Regression Tests run `51506412462` completed successfully:
  compileall passed and the full deterministic suite reported **367 passed**.

### Winner technical-feature research — implementation in draft PR #133
- Added `data/winner_feature_research.py`:
  - stores normalized 0..1 component-grade snapshots under `feature_*` columns;
  - evaluates feature ranks only after the chronological holdout split date;
  - compares same-date top/bottom feature quintiles for each forward horizon;
  - reports pooled and daily Spearman association, positive-day consistency,
    top-minus-bottom forward-return spread, and sample counts;
  - fails closed when the test boundary, feature snapshots, or sample coverage
    is missing.
- `data/backtest.py` now attaches point-in-time technical component snapshots
  to composite-score walk-forward trade rows.
- `run_backtest.py` writes:
  - `reports/winner_technical_feature_research.json`
  - `reports/winner_technical_feature_associations.csv`
- Added `tests/test_winner_feature_research.py` and
  `docs/WINNER_FEATURE_RESEARCH.md`.
- Feature families covered are the existing normalized scorer components:
  trend/moving averages, Ichimoku, Supertrend/SAR consensus, anchored VWAP,
  pullback quality, MACD, RSI, ROC, MFI, oscillators, squeeze context, volume
  expansion/relative volume, CMF, OBV, AD accumulation/distribution, and ADX/DI.

### Interpretation and constraints
- This is a research instrument, not evidence that any listed feature already
  predicts successful Tehran stocks. No new empirical winner cohort has yet
  been produced from a fresh full-universe backtest.
- No production technical-score weights, signal-quality formula, live ranking,
  entry review, or buy eligibility are changed by PR #133.
- The analysis is restricted to the existing scanner shortlist and therefore
  remains exposed to shortlist/survivorship bias, overlapping forward windows,
  incomplete historical corporate-action adjustment, and incomplete
  canceled/block-trade volume reconciliation.
- Feature associations are descriptive, not causal and not win probabilities.
  Multiple comparisons across many features/horizons require independent
  replication before any score-weight change.
- The full scanner's latest live TSETMC access problem remains unresolved.
  No current live quote, fresh scan output, or fresh historical winner result
  is claimed by this checkpoint.
- Do not merge PR #133 without a separate explicit user authorization. First
  inspect its CI after the final documentation commit and then run the
  independent backtest workflow against a fresh scanner artifact when a
  successful full scan is available.


### Winner/loser feature-profile refinement — 2026-12-24
- Extended PR #133 to compare feature values directly between the forward-return
  top quintile ("winners") and bottom quintile ("losers") on each signal date
  and horizon, in addition to feature-ranked return spreads.
- New direct-profile fields include mean feature value in forward winners and
  losers, winner-minus-loser feature difference, and the fraction of dates on
  which the difference is positive.
- Latest code/test commit: `9aaca2aaa5662657196a1d33153d8256f96ce316`.
- Latest complete deterministic CI run: `51506660222`, success; compileall
  passed and **367 tests passed**.
- This remains a draft PR and is not merged. The main branch remains at
  `033d8acaa40de5120ba1b45950db8fda98826c49`.
- A fresh full-universe scanner artifact and the independent backtest workflow
  have not yet produced empirical results for this research. Therefore no
  Tehran-market feature has yet been confirmed as a repeatable winner predictor.


### Follow-up audit — 2026-12-24 (current continuation)
- Reviewed the two latest scheduled scanner failures:
  - run `51303718766` (2026-12-23 09:58 UTC)
  - run `51286882082` (2026-12-23 08:29 UTC)
- Both failed only at the MarketWatch source acquisition step. The logs show
  repeated TCP connect timeouts to `cdn.tsetmc.com:443` and DNS resolution
  failure for `cdn10.tsetmc.com`. Dependency installation succeeded; no
  market data was acquired, so downstream validation was correctly skipped.
  These failures are network reachability problems from the hosted runner,
  not evidence of a scanner scoring or universe-classification defect.
- Both failure artifacts are only about 9.6 KB and represent diagnostics; they
  are not valid price/history or scanner-output datasets.
- PR #133 research threshold was tightened: default minimum cross-section is
  now 10 distinct symbols per signal date/horizon, matching the stricter
  cross-sectional standard already used in score validation. Added a test
  proving 5-symbol dates do not count as evidence.
- Latest PR #133 branch head: `abdbd3d761c778261df4e916b9959a2244c6ef5e`.
  Earlier tested code head `85dac37501a73d430675034d6be845f0e8e7cd91`
  passed CI run `51506842386`; the newer threshold/test/doc commits have not
  yet received a verified CI run. Do not describe the current branch head as
  fully tested.
- PR #133 remains draft and unmerged. Main remains
  `033d8acaa40de5120ba1b45950db8fda98826c49`.
- No fresh scan, winner feature results, or live quotes are available. No
  production score weights or buy rules have been changed.



## Superseding continuity checkpoint — 2026-12-24 (after PR150/151)

This section supersedes all older statements above about PR #133 being open, PRs #129–#139 not yet merged, the main branch SHA, or the absence of the later diagnostics. Historical entries are retained for audit chronology only.

### Verified current GitHub state
- Main HEAD: `2620de97ee56a19c855901ce2cbc2785b769af4e`.
- PR #148 merged: `7c56725e181726d4c4fab8d5625534204286176d` (Tindex connectivity control and source acceptance gates).
- PR #150 merged: `0a711c3e7a5d7bc2fda020ed96503e840d414862` (transport vs HTTP response classification).
- PR #151 merged: `2620de97ee56a19c855901ce2cbc2785b769af4e` (diagnostic continuity checkpoint).
- Latest open PR observed is #54, the separate Apall/options workstream; do not alter it as part of the Tehran stock scanner.
- Main regression run `51545056994` on code-equivalent revision `0a711c3e...`: 379 passed.
- PR #151 regression run `51545121062`: success.
- Latest route diagnostics `51545057030`: Ubuntu and Windows jobs completed. GitHub API HTTP 200; Tindex and MajidAPI unauthenticated probes HTTP 401; TSETMC CDN, CDN mirror, official WebGW and REST docs HTTP 0/transport-unreachable. Official WebGW market date/cash/ETF probes timed out on both systems.
- A green route-diagnostics run means probe jobs completed, not that data sources were available.

### Live-data status and historical evidence
- Full scanner run `51515121132` failed at MarketWatch acquisition; no usable scan summary, ranking, or investor PDF was produced.
- Earlier run `51509314245` failed similarly.
- Historical run `46725914984` (1 Dec 2026) did receive a 3,930-row MarketWatch payload, but daily-history requests then timed out. Therefore the connectivity issue predates the 24 Dec exchange closure and has varied by endpoint.
- Market closure can explain no current-session trades, not DNS/TCP failure. On a closed day, any usable snapshot must be timestamped and labeled previous-session data.
- No production replacement source is approved. Tindex requires a user-owned token and its free quota may not support full-universe history; MajidAPI returned 401 without authorization. No paid API, proxy, BrsApi or stale-quote fallback was added.

### Technical winner research — do not lose this priority
- Two distinct report streams are implemented:
  1. Shortlist backtest: `winner_technical_feature_research.json` and `winner_technical_feature_associations.csv`.
  2. Full-current-universe validation: `technical_universe_winner_feature_research.json` and `.csv`, generated by `run_universe_validation.py` for score-ready observations from all regular common stocks in the latest MarketWatch snapshot.
- The main workflow queues full-universe validation only after successful core scan; scheduled validation runs after-close. Because the core scan failed, no fresh empirical full-universe winner report exists yet.
- Both pipelines are descriptive-only, use chronological holdout, one averaged observation per symbol/date/horizon and minimum 10 distinct symbols per daily cross-section. They do not modify live weights or entry gates.
- Full-current-universe research still has survivorship bias because historical point-in-time membership is not reconstructed. Corporate-action and canceled/block-volume data remain limitations.
- Documentation was corrected to distinguish shortlist research from full-current-universe research.

### Universe, reports and workflow state
- Raw MarketWatch coverage is audited by flow/yVal and exact ins_code, but explicitly remains `observed_not_completeness_certified`.
- Fixed fund groups remain exact code+symbol matches; no widening based on a target count.
- Main workflow preserves manual dispatch and two schedules: 07:30 UTC (11:00 Tehran) and 10:00 UTC (13:30 Tehran), Saturday–Wednesday. From 8 Dey 1405, specified Tehran Exchange markets move continuous trading to 09:00–13:00 and closing auction in first/second stock markets to 13:15–13:30; check scope and later notices before generalizing to Farabourse.
- Scanner step cap 30 minutes; main job cap 40 minutes; full-universe validation cap 45 minutes after successful scan.
- Investor PDF and independent backtest are queued only after successful core scan; no PDF currently exists from the latest failed scan.
- `docs/OPERATIONS_AND_HANDOFF.md` and `docs/WINNER_FEATURE_RESEARCH.md` were refreshed in the documentation PR associated with this checkpoint. The older historical sections in this file are intentionally retained; this section is the current state.

### Remaining work in execution order
1. Resolve a permitted, free market-data source or legitimate accessible TSETMC runner environment; verify licensing, full coverage, stable IDs, OHLCV history, freshness and request quota before production.
2. On the next actual Tehran stock-market session, inspect pre-open/intraday/after-close route and payload timestamps, row counts, unique IDs, yVal/flow distribution, price semantics and daily history; repeat across at least three sessions.
3. Once a core scan succeeds, inspect both full-universe validation and winner-feature JSON/CSV; report feature/horizon sample sizes and uncertainty. No weight changes without independent replication.
4. Reconcile yVal=300 MarketWatch IDs against regular/special outputs by exact ins_code and authoritative market universe.
5. Generate and inspect Persian investor PDF only from a successful current scan artifact.
6. Continue separate regular/block trade and canceled/unknown status volume reconciliation; do not infer cancellations from unexplained differences.
7. Preserve corporate-action adjustment uncertainty and do not claim certified total-return history without evidence.
8. Recheck artifacts/releases and all workflow outcomes after each successful scan. Do not repeat full scans while TSETMC routes remain unreachable.

### Operational constraints reaffirmed
- Tehran scanner is priority #1; Apall/options work is separate.
- No paid service, proxy, BrsApi or unapproved data source.
- No secret pasted into chat or committed to source.
- No stale cached quote presented as live.
- No production score-weight/entry-gate changes based on descriptive winner research.
- Never claim a test, full scan, report or PDF without inspecting its run/artifact.


## Superseding checkpoint — 2026-12-24 (five-horizon winner research and provider review)

- PR #152 merged as `aa673372700ad7a3c7535ac0df0b3ba2076a8398`; it refreshed the stale operations handoff, clarified the two winner-research pipelines, and appended the current verified project state. Its PR regression run `51546433152` succeeded.
- PR #153 merged as `3407de33e333fb66e0c47c7936e9ba7a55d0624c`.
  - Full-current-universe technical validation now uses 5, 10, 20, 60 and 120 trading-session forward horizons.
  - The predeclared technical-score governance gate requires all five holdout horizons and fails closed if any are missing or fail.
  - Added tests for the five-horizon definition and missing 120-session holdout.
  - PR regression run `51546683922`: **381 passed**.
  - This is a research/validation expansion only; it does not change live score weights, signal-quality formula, entry gates or buy eligibility.
- PR #154 is open for documentation-only review of additional providers:
  - Quantio published free tier: 100 calls/day and 30 days of OHLCV history; not enough demonstrated capacity/history for this project.
  - Fundai endpoints are credit-metered and violate the no-budget constraint.
  - Community TSETMC clients are wrappers, not independent sources; no proxy or paid hosting is authorized.
  - Source review references are in `docs/MARKET_DATA_SOURCE_EVALUATION_2026-12-24.md`.
- PR #153's 120-session holdout still needs real empirical output. With 500 sessions and the 30% chronological test split, the sample can be thinner than short horizons; the report must show actual observations/dates and fail closed if below thresholds. Do not infer the long-horizon feature signal from shorter horizons.
- Current main after PR #153: `3407de33e333fb66e0c47c7936e9ba7a55d0624c` (unless later commits supersede).
- The latest full scanner is still blocked at MarketWatch acquisition; no fresh full-universe validation or investor PDF exists. The next valid session test remains necessary after a permitted data source becomes reachable.


## Superseding checkpoint — 2026-12-24 (provider review and five-horizon winner research complete)

- Current main at checkpoint: `34264c6848805aa421e43335dc9cdde1b1f75dd2`.
- PR #152 merged as `aa673372700ad7a3c7535ac0df0b3ba2076a8398`: refreshed operations handoff and clarified the two winner research pipelines.
- PR #153 merged as `3407de33e333fb66e0c47c7936e9ba7a55d0624c`: full-current-universe validation expanded from 5/10/20 to 5/10/20/60/120 sessions; governance requires all five and fails closed if any are missing/failed. Regression run `51546683922`: 381 passed.
- PR #154 merged as `7d8860b7175c386d8ba6382ee1ce46fcbceecd8f`: Quantio free tier (100 calls/day, 30 days OHLCV) rejected for inadequate demonstrated coverage/history; Fundai credit-metered and rejected due no-budget constraint; community TSETMC wrappers documented as non-independent.
- PR #155 merged as `34264c6848805aa421e43335dc9cdde1b1f75dd2`: shortlist walk-forward default horizons and report metadata now use the same 5/10/20/60/120 sessions. Regression run `51547408558`: **382 passed**.
- Both winner-research pipelines now cover short and medium horizons, but no empirical report exists yet because the latest core scanner artifact is unavailable due MarketWatch transport failures. Do not treat the five-horizon code change as evidence that any feature predicts winners.
- Latest route diagnostics remain run `51545057030`: Ubuntu and Windows can reach GitHub API but TSETMC CDN, mirror, official WebGW and REST docs remain transport-unreachable; Tindex and MajidAPI return HTTP 401 unauthenticated.
- Latest full scan `51515121132` still failed before producing usable reports. No PDF, full-universe report, or current market ranking is available.
- Next open session remains the required three-stage live-data verification (pre/intraday/after-close) across at least three sessions, but no repeated full scan should be run while the same routes remain unreachable.
- Current open PRs after the above merges: #54 only, belonging to separate Apall/options work. Leave it untouched.


## Superseding checkpoint — 2026-12-24 (500-session backtest default)

- PR #157 merged as `b8ccfbce348b8a6547d034f27f70ce178191e470`.
- Optional walk-forward backtest default lookback is now 500 sessions, matching the scheduled backtest workflow. This supports the 120-session medium-term horizon alongside the 120-session composite-score warm-up and leaves a materially larger chronological test period than the former 250-session default.
- Regression run `51547882235`: **383 passed**.
- This is an independent backtest configuration change only; live scanner timeout, workflow schedules, score weights, signal-quality formula, entry gates and data-source selection are unchanged.
- Current main at checkpoint: `b8ccfbce348b8a6547d034f27f70ce178191e470`.
- Latest open PR observed remains #54, the separate Apall/options workstream. No scanner PR remains open from the recent work.
- The latest full scanner run still fails at TSETMC MarketWatch transport acquisition; no fresh empirical winner research or investor PDF exists. The five-horizon research code and 500-session backtest default are tested, but they must not be presented as empirical results until a successful source artifact is processed.


## Superseding report-freshness checkpoint — 2026-12-24

- Last successful full scanner: run `49753192453` (2026-12-16 08:26 UTC, source commit `01369d78b12e5076673396f3abef49cfd307acb3`).
- Last successful investor PDF job: run `49755157717`, source scan `49753192453`. It generated 20 candidate cards, recovered 20/20 histories, validated 20/20 charts, used PersianSans + RTL shaping, and produced a 9,842,812-byte PDF.
- The `latest-report` release asset was last updated 2026-12-16 08:38 UTC. It is the latest available PDF but is eight days old as of 24 Dec. It is historical context only, not current market guidance.
- The PDF correctly marks `entry_review_enabled=false` and explicitly warns that trade levels came from the 15 Dec completed daily candle while the quote was timestamped 16 Dec. No entry should be executed from it without fresh recalculation.
- Full-universe validation was skipped on run `49753192453` because that run was not the after-close schedule; no empirical full-universe winner feature output exists yet.
- The backtest job `49755154264` for the same source run failed at its 65-minute step timeout after repeated daily-history ConnectTimeouts. The current circuit-breaker code was introduced later; deterministic tests cover it, but a live outage test remains outstanding.
- The latest 24 Dec scanner attempts `51509314245` and `51515121132` failed at MarketWatch acquisition and produced no current report.


## Superseding checkpoint — 2026-12-24 (report freshness and backtest circuit breaker)

- PR #159 merged as `909e772ddfd2f3b2818bd254dbd750806a480954`: core scanner failures mark the latest PDF release stale; investor-report publishing validates the source scan and writes source timestamps.
- PR #160 merged as `9e9680eaf775408e56bbbcdfc7e326265f6fd97d`: integration test simulates repeated TSETMC ConnectTimeouts across 10 candidates and verifies the backtest stops at the configured threshold, marks partial results invalid for governance, and skips the remaining 7 instruments. Regression run `51549816391` passed 387 tests.
- PR #161 merged as `c71a279a5e0345b3873e154d50518d1198122d35`: added `GH_REPO` to the push freshness workflow; its first run before this fix could not locate the release.
- Corrected freshness workflow run `51550224867` completed successfully. GitHub release `latest-report` now explicitly states `STALE / NOT CURRENT` and points to failed core scanner run `51515121132`. The PDF asset itself remains from 16 Dec 2026 and is not current.
- Latest main regression run `51550224986`: **387 passed**.
- Last successful core scan remains `49753192453` (16 Dec 2026); last investor report job `49755157717` succeeded for that source, but the latest full scanner attempts on 24 Dec failed at MarketWatch.
- Last backtest timeout `49755154264` occurred before the current transport circuit breaker was added. The new integration test verifies current stop behavior; a live outage test is still outstanding because the provider is unreachable.
- Current main at checkpoint: `c71a279a5e0345b3873e154d50518d1198122d35`.
- Open PR #54 remains the separate Apall/options workstream; do not modify it in the Tehran scanner project.


## Superseding checkpoint — 2026-12-24 (five-horizon winner evidence gate)

- PR #163 merged as `6db7c4f7712e5ec2de91439ecfc19c3251beff19`.
- Both shortlist backtest and full-current-universe winner research now receive the configured required horizons `(5, 10, 20, 60, 120)`.
- Winner research is labelled `completed_descriptive_only` only if each required horizon has at least one feature/horizon pair meeting the minimum observation and cross-sectional-date thresholds. Missing and observed-but-insufficient horizons are reported separately; partial evidence is labelled `partial_horizon_evidence`.
- The audit definition of forward winners/losers was corrected to distinguish outcome-ranked return quintiles from feature-ranked quintile return spreads.
- PR regression run `51553047494`: **389 passed**. Main post-merge run `51553250275` was queued/in progress when this checkpoint was prepared; verify before claiming main verification.
- Rechecked official Tindex developer docs on 24 Dec 2026: anonymous requests return 401; free tier requires a personal token, is limited to 3 requests/minute and 300/day, and published history/candles are capped at 100 days. The docs describe 1,644 active Tehran Stock Exchange tickers in one category but do not establish full بورس/فرابورس/پایه coverage or 500-session OHLCV. It is not approved as the primary scanner/backtest source. No token, integration, paid service, proxy or BrsApi was used.
- TSETMC remains unreachable from both GitHub-hosted Ubuntu and Windows runners in the latest diagnostics; this is a transport issue, not merely a market-closed empty-session response.
- Current main at checkpoint: `6db7c4f7712e5ec2de91439ecfc19c3251beff19`.

- Main post-merge regression run `51553250275` completed successfully: **389 passed** on `6db7c4f7712e5ec2de91439ecfc19c3251beff19`.


## Superseding checkpoint — 2026-12-24 (scheduled route diagnostics)

- PR #165 merged as `be184934b283ece697795264197959acfdf82de2`.
- Read-only Market Data Route Diagnostics now run on Tehran market days (Saturday–Wednesday) at 08:45 Tehran pre-open, 11:00 intraday and 14:15 after-close; manual dispatch and both Ubuntu/Windows matrix legs remain.
- PR regression run `51553862956`: **390 passed**. Dual-OS route diagnostics run `51553862939` completed successfully; Ubuntu and Windows probe jobs both completed, which confirms diagnostics ran, not that TSETMC routes became reachable.
- The latest Ubuntu probe still showed TSETMC CDN, mirror, legacy, official WebGW and REST docs as transport-unreachable; Tindex and MajidAPI returned HTTP 401 without user credentials; GitHub API remained HTTP 200. Official WebGW market-date/cash/ETF endpoints timed out.
- PR #163 merged as `6db7c4f7712e5ec2de91439ecfc19c3251beff19`: winner research requires sufficient evidence for every configured horizon (5/10/20/60/120); missing/insufficient horizons are explicitly audited.
- PR #164 merged as `2fb142e8b084f1f0e32bab19a1d1344d8e1df085`: documented official Tindex free tier (token required; 3 req/min; 300/day; 100-day history limit) and rejected it as a primary source for 500-session/full-market needs.
- Latest main at this checkpoint: `be184934b283ece697795264197959acfdf82de2`. Post-merge main regression/diagnostics runs `51554704030` and `51554704095` were queued; inspect before marking final main verification complete.
- The last full scanner run remains `51515121132`, failed at MarketWatch acquisition. The latest PDF asset remains 16 Dec 2026 and the `latest-report` release is marked `STALE / NOT CURRENT`.
- No data provider, credential, paid service, proxy, BrsApi, production fallback, score weight or entry gate was changed.

- Main post-merge deterministic regression run `51554704030` completed successfully: **390 passed** on `be184934b283ece697795264197959acfdf82de2`. Post-merge route diagnostics run `51554704095` is still in progress at this checkpoint.

- Post-merge main dual-OS route diagnostics run `51554704095` completed successfully on Ubuntu and Windows. Both reproduced the same destination-specific pattern: 8 market-data routes were transport-unreachable; 4 routes were HTTP-reachable (MajidAPI/Tindex returned 401, GitHub API returned 200); all 3 official WebGW probes timed out.


## Final handoff verification — 2026-12-24

- PR #166 merged as `e76eb590539477adbe53a840e17093413ec34994`; it records PRs #163–#165, five-horizon evidence gating, provider limits, scheduled route diagnostics and the current data outage.
- Latest main code verification remains run `51554704030`: **390 passed** on `be184934b283ece697795264197959acfdf82de2`. PR #166 is documentation-only; its regression run `51555187952` also passed **390 tests**.
- Latest main route diagnostics run `51554704095` completed successfully on both OSes; TSETMC routes and official WebGW remained unreachable, MajidAPI/Tindex required authorization, and GitHub API remained reachable.
- Freshness workflow after PR #166, run `51555468736`, completed successfully. Release `latest-report` remains explicitly `STALE / NOT CURRENT`; the PDF asset remains dated 16 Dec 2026.
- Main at final handoff: `e76eb590539477adbe53a840e17093413ec34994`. Only open PR is #54 for the separate Apall/options project; it remains untouched.


## Superseding open-items audit — 2026-12-24

- Main at audit: `1aade4515b358d93574dffd6fa72a732b97c0ba3`.
- GitHub audit found no open scanner PRs and no open repository issues. The only open PR is #54, a separate Apall/options project; it is intentionally untouched.
- Main regression: 390 tests passed (`51554704030`). Latest documentation-only PR regression: 390 tests passed (`51555662190`).
- Freshness workflow `51555858592` succeeded and the latest PDF release remains correctly marked `STALE / NOT CURRENT`; the attached PDF is dated 16 Dec 2026.
- No current full scanner output exists: latest full scan `51515121132` failed at MarketWatch acquisition. No current ranking, full-universe winner research result or investor PDF can be produced until a permitted data source becomes reachable.
- Next scheduled Tehran market day after Thu 24 Dec 2026 is Sat 26 Dec 2026 (5 Dey 1405), subject to exchange holiday notices. Review diagnostics at 08:45, 11:00 and 14:15 Tehran time; do not treat an exchange holiday or closed session as a quote freshness failure.
- Outstanding execution blockers remain: (1) permitted free market-data route/access, (2) at least three-session validation of identity/coverage/freshness/history/price semantics, (3) empirical five-horizon winner research, (4) exact-ins_code full-market coverage reconciliation, (5) new investor PDF from a successful current scan, and (6) corporate-action and block/canceled-volume data limitations.
- No paid service, credentials, proxy, BrsApi, production fallback, score weight or entry rule was changed.


## Historical as-of snapshot importer — 2026-12-24

- PR #169 introduces an offline, date-pinned technical-score snapshot utility for supplied normalized OHLCV CSV data.
- Strict controls: valid Gregorian YYYYMMDD, exact target-session bar per instrument, 120-session minimum by default, unique instrument/session rows, OHLCV validation, no future rows used, optional yVal=300 validation (if yVal column exists, every row must be classified).
- Uses the existing production indicator and technical scoring functions. Does not change live scanner, score weights, entry gates, providers, credentials, proxy, BrsApi or Apall/options.
- Outputs a ranked technical snapshot CSV and audit JSON. The signal-quality score remains explicitly heuristic and not a profit probability. No forward returns, liquidity audit, trade plan or investor PDF are generated.
- PR regression run `51620156384`: **395 passed**. An earlier run exposed a digit-regex bug; fixed before the successful run.
- For target 2026-12-21 (30 Azar 1405), current repo assets are insufficient: universe snapshot release contains assets only through 2026-12-15; the two 21 Dec full scanner attempts failed before report artifacts. No genuine 30 Azar OHLCV history is currently archived in the repository.
- Required next input: a permitted, verified OHLCV CSV with ins_code, symbol, date, open, high, low, close, volume, preferably yVal, covering at least 120 sessions through 2026-12-21 and including all desired common stocks. The new importer can then generate a historical technical ranking without future-data leakage.


## Final 24 Dec 2026 continuation — historical import and legacy route audit

- PR #169 merged as `350cd104dee9d72dab46e7d57981db208c682a25`: offline historical as-of technical snapshot importer added. PR #169 full regression: **395 passed** (`51620468991`); post-merge main regression: **395 passed** (`51620682064`).
- Importer requires exact target-session bars, 120 sessions by default, unique instrument/session rows, valid OHLCV and strict yVal=300 when the column is present; excludes all future rows before calculating indicators. Uses existing production indicator/scoring functions, does not alter live scan or scoring weights. Outputs CSV ranking and audit JSON only.
- PR #170 merged as `4679628da50fa03240c9a765b89175d24589d2ae`: diagnostic-only probes added for legacy TSEv2 HTTP market watch, legacy per-instrument HTTP daily history and HTTPS members chart history.
- PR #170 regression run `51621248212`: **398 passed**. Both OS diagnostics jobs in `51621248165` completed. All three added endpoints timed out at TCP connect on Ubuntu and Windows (HTTP 0); no fallback route was found. Plain HTTP is not approved for production regardless.
- Post-merge main regression `51621778332`: **398 passed** on `4679628da50fa03240c9a765b89175d24589d2ae`. Post-merge route diagnostics `51621778162` were still running when this note was prepared.
- The 2026-12-21 (30 Azar 1405) historical report remains blocked by missing target-date OHLCV. Universe snapshot assets exist only through 2026-12-15; the two 21 Dec scanner attempts failed before producing usable artifacts. No genuine historical ranking can be calculated until a licensed/verified OHLCV CSV covering at least 120 sessions through the target date is supplied.
- Current scope boundary unchanged: no paid provider, credentials, proxy, BrsApi, production fallback, scoring-weight changes or Apall/options changes.


## Technical winner research — cross-horizon replication gate (2026-12-24)

- PR #172 merged: `d493ab5365580d90ca735aba7ccdf930e5f1119d`.
- Shared winner-feature research now emits `replication_candidates` in both the shortlist backtest JSON and the full-current-universe validation JSON.
- Qualification is deliberately conservative: same feature direction in at least 3 required horizons; >=200 symbol/date observations and >=20 qualifying cross-sectional dates per horizon; absolute mean daily Spearman >=0.02; agreement among feature-quintile forward-return spread, direct feature difference between forward winners and losers, and >=55% directional consistency across daily observations.
- Candidate status is only `replication_candidate_only`; each record explicitly states `live_score_affected=false` and `weight_change_approved=false`. No live scoring formula, weights, candidate ranks or entry gates changed.
- Added deterministic tests for positive cross-horizon persistence and fail-closed behavior with too few dates. PR regression run `51623355055`: **400 passed**.
- Main post-merge deterministic regression `51623596515` and investor freshness check `51623596580` were queued when this checkpoint was written; inspect before claiming success.
- Empirical limitation unchanged: no fresh full-universe winner feature report can be produced until TSETMC market data is reachable and full-universe history is available. The feature gate may correctly return an empty candidate list. Do not invent a winner feature or adjust weights without actual report rows.
- Remaining research requirements before any production score change: historical point-in-time universe, regime-stratified replication, corporate-action/volume quality, fresh untouched holdout, and adequate independent samples.


### Post-merge verification update — 2026-12-24

- Main post-merge deterministic regression run `51623596515`: **400 passed** on `d493ab5365580d90ca735aba7ccdf930e5f1119d`.
- Investor Report Freshness runs `51623596580` and `51623718418` completed successfully; these are freshness checks only, not a new scan or PDF refresh.
- Latest verified main SHA before this final documentation update: `8a6773ef0106c55c330e7034d12d3be49473a41a`.
- Only open PR is #54, the separate Apall/options project. No Tehran scanner PR remains open.


## Alternative data-source investigation — 2026-12-24

- PR #173 merged as `a1745a644310599077d8c9aee524dd00f567d465`. It adds a token-safe, optional Tindex provider qualification probe; it does not switch production data sourcing.
- PR #173 regression suite: **403 passed** (`51626172725`); main post-merge regression: **403 passed** (`51626702866`).
- Dual-OS no-credential probes confirm both `https://tindex.app/api/public/categories` and `https://api.majidapi.ir/bourse?action=stocks` are reachable from GitHub-hosted Ubuntu and Windows; both return HTTP 401 without credentials, which is an authentication response rather than a transport failure.
- Tindex public docs advertise a free developer API, 300 requests/day and 3/minute, and reference 1,644 active Tehran tickers. The stock-universe and OHLC candle schema still require authenticated verification. Documented history is capped at 100 days, so it does not by itself satisfy the scanner's 120-session winner-research horizon. Tindex docs describe a no-cost manual quota increase request for open-source/research use with source attribution.
- MajidAPI documents stock-list and last-trading-day endpoints and requires a token; exact price, quota, OHLCV history, market coverage, licensing and freshness remain unverified.
- Added `scripts/probe_tindex_provider.py`, gated by repository secret `TINDEX_API_TOKEN`. It checks the stock-universe endpoint, captures only sanitized row/identity metadata, then samples one daily OHLC candle response. It never logs the token or raw payload. The workflow skips this authenticated probe if the secret is absent.
- No production source, ranking, score weights, entry rules, or investor report was changed. Do not activate Tindex or MajidAPI until authenticated schema, instrument identity, full market coverage (including Fara Bourse/base), freshness, units, history depth, licensing and request capacity are verified.
- Tindex dashboard subsequently displayed an explicit provider notice: stock/market endpoints, stock-related indicators, news/articles and several other endpoint groups were disabled due to abuse of the public service; requests to those routes return HTTP 410 Gone. This independently explains the 410 observed by both GitHub-hosted Ubuntu and Windows runners. A valid token cannot restore endpoints retired by the provider.
- Decision: Tindex is disqualified as a Tehran stock-market production source unless the provider officially re-enables the required endpoints or publishes a supported replacement. Do not retry its retired stock routes or feed Tindex data into live scanner / winner research. Keep the token-safe probe only to distinguish authentication status from retired-route status; diagnostics only.
- User may delete the now-unneeded `TINDEX_API_TOKEN` repository secret from Settings → Secrets and variables → Actions → Repository secrets. No need to share the token in chat.

- Authenticated Tindex qualification rerun after the user added `TINDEX_API_TOKEN`: on GitHub-hosted Ubuntu the currently documented `/api/public/categories` control returned HTTP 200 with `success=true`, confirming the token is accepted; the stock-universe route returned HTTP 410 with the provider's explicit withdrawal message. History was correctly not attempted. Both Ubuntu and Windows route-diagnostics jobs completed successfully. The credential is valid; the stock-data API is retired.
- PR #174 merged as `a639fa795bd4b27f1b2bcf040dc7a4f67d7c154c`; its deterministic suite passed **404 tests** (`51633267231`) and dual-OS route diagnostics passed (`51633267323`).


## Free historical data-source investigation — 2026-12-24

- PR #175 merged as `d41027aa2b7aefded5c8e3cb41fd8af010bd4310`. It adds bounded, read-only dual-OS probes for the official Tehran Stock Exchange database portal and FZTA historical CSV portal. No production data path or scoring behavior changed.
- PR #175 regression suite `51634865747`: **405 passed**. Dual-OS route diagnostics `51634865732`: both Windows and Ubuntu jobs completed successfully.
- Official Tehran Stock Exchange database: public exchange announcement says the portal provides raw market variables free of charge, up to 100 variable slots per extraction panel, and up to 17 years for relevant historical series. Official entry URL: `https://www.tse.ir/tsedb/main-page`. Both GitHub-hosted Windows and Ubuntu runners timed out connecting to this host, so automated Actions access is not available from the current runners. Coverage of Fara Bourse/base market, OHLCV field availability, downloadable formats, and any access/terms details still require portal verification. Potentially useful for historical research, not presently an automated source.
- FZTA historical-data portal: `https://fzta.trade/market-data` and `https://fzta.trade/data`. Both URLs returned HTTP 200 from GitHub-hosted Ubuntu and Windows. Provider advertises free CSV download after account login, daily/weekly Iranian market data, OHLCV columns, and 4,800+ Iranian symbols including stocks, indices and commodity instruments; the headline total is not an ordinary-equity universe count. It applies a daily download cap. It is a third-party manual-download candidate, not an API/production feed. Provenance, licensing/redistribution rights, exact share coverage (especially Fara Bourse/base), adjusted/unadjusted semantics, units, freshness, and automation terms remain unverified.
- MajidAPI market endpoints `/bourse?action=stocks` and `lastTradingDay` returned HTTP 401 on both runner OSes in the latest diagnostics. Documentation alone is insufficient to qualify it; it would need provider-issued credentials and quota/terms validation. Do not treat it as free anonymous access.
- Official `webgw.tse.ir`, TSETMC CDN, legacy endpoints and REST docs remain transport-unreachable from both runner OSes; the official webgw artifact explicitly records timeouts on all three endpoints. TSETMC market website is also unreachable from the runners. This remains a network-path issue, not a market-holiday-only explanation.
- Next: qualify a small FZTA CSV sample manually before any importer is considered. Validate CSV schema, OHLCV integrity, Persian symbol/ISIN mapping, market labels, date continuity, rial/toman units, adjusted/raw prices, corporate actions, source terms, and freshness. A sample can support research/import testing only; it cannot authorize an automated live fallback.
- Technical winner research remains active but has no new empirical winner report because the latest scanner data acquisition failed. The cross-horizon replication gate remains diagnostic-only; no live weights, rankings, entry gates or signal probabilities were changed. Do not claim a feature is a winner without inspected out-of-sample report rows.
- The separate PR #54 belongs to the Apall/options project and must remain isolated from the Tehran scanner.

- FZTA terms review (2026-12-24): the provider explicitly prohibits automated access/extraction, bots and programmatic service calls (terms clause 49), and restricts reposting service outputs without prior written permission (clause 48). Its free CSV feature is therefore a manual-download-only research candidate, not an automated scanner fallback. Public documentation currently states up to 10 files and 50,000 candles/day on a free account; daily/weekly OHLCV, adjusted prices by default, 3,900–4,800+ Iran-market instruments depending on page, and free login-only downloads. These figures are provider claims, not independently audited coverage.
- FZTA's own FAQ says Iran stocks are adjusted by default, only daily/weekly are available, and both TSE and Fara Bourse are included. For any manually supplied CSV, validate adjusted-vs-raw semantics, units, symbol/market identity, row continuity, and licensing before analysis. Never automate extraction or scrape the authenticated data service.
- A practical research-only path is to obtain a small manually downloaded CSV sample from FZTA or a limited panel from the official TSE database and inspect its structure/quality. Do not upload or commit large proprietary datasets to the public repository. This can validate the winner-research import path but does not solve live full-universe scanner acquisition.


## TSETMC historical request variants and Tindex token qualification — 2026-12-24

- PR #176 merged as `c2fd33521cc02624563d16c8c2eb9cc502cb80e2`. It adds read-only probes for the historical no-query CDN request, current parameterized request, IPv4, HTTP/1.1 and legacy MarketWatchInit IPv4. No production source, scoring, or winner-feature logic changed.
- PR #176 deterministic tests passed (407 tests). Dual-OS route diagnostics run `51638356886` completed successfully on Windows and Ubuntu.
- Result on both runner OSes: historical no-query CDN request, current parameterized CDN request, IPv4 variant, HTTP/1.1 variant, and legacy MarketWatchInit all timed out before TCP connect (HTTP 0, remote IP null). TSETMC website and official webgw gateway also timed out. GitHub API remained HTTP 200. This makes request parameters/protocol family an unlikely root cause; runner-to-TSETMC network path is the current blocker. It does not establish why the route is unavailable.
- The repository secret `TINDEX_API_TOKEN` is correctly passed to the authenticated probe and is NOT logged. On the Ubuntu diagnostic job, Tindex authentication returned HTTP 200 with success=true; therefore the token is valid. However, the documented stock-universe endpoint `/api/public/stocks/by-category/stock-energy?page=1&per_page=5` returned HTTP 410 with provider message that this endpoint has been withdrawn following abuse. Sample stock history was therefore not attempted. This is not a token problem.
- Tindex public developer documentation currently describes 1,644 active Tehran tickers and points to the withdrawn stock route; the API also documents a free tier limit of 3 requests/minute and 300/day. Even if the provider restores stock access, quota/coverage and data freshness must be reconciled before considering a full-universe scanner source. Do not query thousands of histories or add Tindex as a production source until the provider supplies a supported stock endpoint and acceptable quota/terms.
- Tindex API docs: `https://tindex.app/developers/`; provider states all public API calls require the user's Bearer token and that the stock endpoint is withdrawn. The token must remain only in GitHub Actions Secrets; never paste it into chat, code, issue text, logs or artifacts.
- Next: request the provider's currently supported replacement endpoint for the stock screener and OHLC history, expected market coverage (TSE/Fara/base), update cadence, history length, symbol/ISIN identifiers, price units/adjustment semantics, rate-limit upgrade path and redistribution terms. Until answered, Tindex is authenticated but not a usable stock feed. Preserve the existing TSETMC acquisition path and do not fabricate live prices.


## Follow-up: post-merge route checks and alternative-source qualification — 2026-12-24

- PR #179 merged as `3853bfc03306d06e79d8459c4708cbf75e6d299a`. It adds read-only HTTP port-80 probes for the TSETMC CDN MarketWatch and legacy MarketWatchInit routes. No production transport fallback was added.
- Main regression run `51643954866` completed successfully after this merge.
- Main route diagnostics run `51643954904` completed on Ubuntu and Windows. The Windows route log records both HTTP port-80 probes as curl exit 28, HTTP 0, remote_ip null, DNS resolved, TCP connect 0.0, 10-second timeout. GitHub API control returned HTTP 200. HTTPS TSETMC route checks also continue to fail before TCP connection. This supports destination-specific transport unreachability from GitHub-hosted runners, not market-closed empty data.
- Tindex control endpoint `https://tindex.app/api/public/categories` is network reachable from Windows (HTTP 401 without auth). Authenticated stock universe probe still reports token valid but old stock-category route withdrawn (HTTP 410); no history probe was attempted. Do not retry high-volume history calls until provider documents a supported replacement.
- Evaluated Quantio public offer as a possible supplemental source: public page advertises Free tier at 100 calls/day and 30 days of OHLCV history, updated once daily after market close. This is not sufficient as the sole source for the full ~700-symbol universe and short/mid horizon historical validation without additional provider terms/quota; do not integrate as production source.
- Open-source TSETMC client libraries are wrappers around the same upstream exchange endpoints; swapping libraries alone cannot repair a blocked network route. One current community source documents the same CDN and webgw hosts and notes gateway access limitations; treat as diagnostic evidence only, not official guarantee.
- Current blocker remains obtaining an authorized execution environment with actual TSETMC reachability or a provider-supported, licensed feed with enough coverage/history/quota. The separate runner repository still uses GitHub-hosted Ubuntu and therefore does not change the egress path. No self-hosted runner has been configured because it requires a continuously available machine with secure registration; do not ask user to expose runner tokens in chat.
- Technical winner/loser research remains descriptive and unchanged. Do not tune live weights or claim win probabilities from the current incomplete source data.


## Follow-up verification — TSETMC, Tindex and winner research (2026-12-24)

- Post-PR181 route diagnostics run `51649209466`:
  - Ubuntu job `159650674459` completed successfully as a diagnostic workflow; TSETMC CDN HTTP/HTTPS and official `webgw.tse.ir` probes still report curl exit 28, HTTP 0, remote_ip null, TCP connect 0.0, ~10s timeout. GitHub API remains reachable. Windows job `159650674577` shows the same pattern.
  - macOS job `159650674032` remained queued at the time of this checkpoint. No macOS reachability conclusion can be drawn yet.
- Tindex authenticated probe on Ubuntu confirms the configured repository token is valid: authentication check HTTP 200. The stock-universe endpoint responds HTTP 410 with provider message that the endpoint has been withdrawn from the public API following repeated abuse. Sample history was correctly not attempted. Current status: `token_valid_stock_route_unavailable`; do not change token or retry withdrawn route. Request supported replacement endpoint from Tindex provider.
- Technical winner research docs reviewed. Both shortlist and full-current-universe pipelines cover 5/10/20/60/120 session horizons. A cross-horizon replication gate is implemented: a feature is only a replication candidate if it meets predeclared observation/date, rank association, quintile spread, direct winner-vs-loser difference and consistency criteria in at least 3 required horizons. It explicitly does not change live scores/weights or authorize entries. The full-current-universe stream remains current-constituent rather than point-in-time historical universe, so survivorship bias remains.
- No new empirical winner report is available because the latest full scan failed during MarketWatch acquisition. Do not infer winners or adjust score weights from the current empty/incomplete data.
- Next actions: poll macOS job; contact Tindex for supported stock-universe/history endpoint and terms; continue only with sources that meet coverage/freshness/history/licensing requirements; keep full scan disabled until data route passes validation.


## Community implementation review — network boundary clarified (2026-12-24)

- Reviewed current community projects:
  - `Fazel94/yfinance-ir` explicitly documents that TSETMC CDN drops foreign IPs and requires an Iranian IP. This is community-maintained evidence, not an official TSETMC statement, but it matches the repeated GitHub-hosted runner failures and the user's successful direct phone test without VPN.
  - `m-abdi/tse-client` also documents that its client must run on a server inside Iran because TSE data servers are not accessible from outside Iran.
  - `mahs4d/tsetmc-api` wraps the same TSETMC upstream sources; changing Python libraries does not alter source-IP routing.
  - `BabakEslami/tse-market-data` documents the legacy Excel MarketWatch endpoint at `old.tsetmc.com/tsev2/excel/MarketWatchPlus.aspx?d=0` as a possible fallback when the CDN MarketWatch JSON is empty. This remains an unverified community endpoint for this repository and still belongs to the TSETMC network boundary; diagnostic-only, not production-approved.
- Consequence: stop adding OS/browser-header permutations as a presumed fix. GitHub-hosted Ubuntu/Windows/macOS are not a credible route to TSETMC if egress is filtered by source geography/network. The current macOS job `159663694561` remained queued; even a success would need content/coverage verification.
- No free, licensed, full-coverage third-party OHLCV source has yet been verified. A community library is not a data provider and cannot bypass upstream reachability.
- Practical options consistent with the no-budget constraint:
  1. obtain a provider-supported feed/API with documented free quota and full instrument/history coverage; or
  2. use a user-controlled, already available in-country device/connection only if the user explicitly wants to configure an authorized data-export workflow. This is not yet automated and must not expose credentials or run an unattended relay.
- Do not use proxies, unauthorized relays, residential-IP workarounds, or ask the user to paste runner registration tokens. Do not configure a self-hosted runner without a trusted, continuously available machine.
- Next: stop expanding route diagnostics; get written Tindex replacement-route confirmation or test another genuinely independent documented provider; otherwise propose a limited manual snapshot import only as a temporary bridge. Preserve technical winner/loser research; it remains unvalidated on current complete data and must not alter live weights.


## Data-source decision review — community experience and free alternatives (2026-12-24)

- Rechecked the latest route diagnostics run `51653080895`: Ubuntu and Windows completed the diagnostic job; macOS `159663694561` is still queued. No new macOS result exists. Do not claim the matrix is complete.
- The diagnostics script already probes the legacy full-market Excel endpoint `https://old.tsetmc.com/tsev2/excel/MarketWatchPlus.aspx?d=0`, legacy MarketWatchInit, members-chart history, CDN primary/mirror, webgw, and new REST docs. No new OS/header permutations should be added absent a specific hypothesis.
- Community sources corroborate the observed network boundary: `m-abdi/tse-client` says TSETMC data servers are not accessible outside Iran; `BabakEslami/tse-market-data` documents CDN and webgw routes and says webgw is reachable only from Iranian IPs. These are community reports, not official service guarantees. Source references reviewed: crates.io `tse-client`, GitHub `BabakEslami/tse-market-data` and its ENDPOINTS.md.
- Tindex documentation is internally inconsistent for our use case: current public developer docs describe the stock screener path in the symbol reference, but also state all 1,644 tickers are under stock-energy while board/category indicator examples show only index/energy benchmarks. The prior authenticated stock route returns HTTP 410 withdrawn. The documented `boards/market` and `indicators/by-category/stock-energy` are index/indicator feeds, not proven equity universe/history endpoints. The existing PR182 diagnostics added these routes; do not treat successful responses as stock coverage.
- Quantio advertises a $0 free tier with 100 MCP calls/day, 10 req/min, daily EOD updates, and only 30 days of OHLCV history. Its entity search, quote, and OHLCV tools are individually free, but there is no verified bulk historical route sufficient to prove 700-symbol full-market coverage under that quota. Not suitable as sole production source or winner research dataset; could be a limited pilot only after user explicitly approves creating an account/key and checking its actual tool schemas.
- Fundai developer docs price per-company history and whole-market watch by credits; excluded under the user's no-budget rule.
- FZTA documents free CSV OHLCV downloads for Tehran stocks after account login. This is a plausible manual bridge for selected symbols/history, not automated all-market feed. No credentials or account were used; terms, market breadth, corporate-action adjustment and batch export limits need confirmation before import.
- Architecture decision: retain TSETMC adapter as preferred source; avoid replacing it with a wrapper library because wrappers use the same upstream routes. Keep all data-source candidates behind a future provider adapter interface and require common schema/quality gates (symbol/ISIN identity, market/board, Jalali/Gregorian session date, rial/toman units, OHLCV validity, duplicate/gap detection, timestamp/freshness, corporate-action adjustment, coverage ratio). Fail closed if gates fail.
- Temporary manual import is not yet implemented; no reliable market data file is available in this chat. Do not fabricate a CSV or use user-provided account credentials. Before building importer, inspect exact FZTA CSV sample/schema and licensing.
- Technical winner/loser research remains in main and is not modified. It requires point-in-time universe data to address survivorship bias; the current full-current-universe pipeline remains biased. Do not change live scoring weights until independent multi-horizon tests have adequate data and transaction-cost modelling.
- No production source approved. Do not trigger full scan until an approved source passes at least three sessions of freshness/coverage/identity validation and the technical research has sufficient history. Continue to avoid paid services, proxy circumvention, BrsApi, and user credential sharing.

## Follow-up — FZTA CSV feasibility and scanner diagnostic workflow repair (2026-12-26)

- Rechecked official FZTA FAQ and market-data pages. FZTA claims:
  - Tehran equities coverage >4,800 symbols (includes equities, related markets/indices/commodities; this is not yet a verified ordinary-stock universe count).
  - Iranian stocks available daily and weekly only.
  - CSV standard schema explicitly documented as Symbol, TimeFrame, Date, Open, High, Low, Close, Volume; alternative MetaStock/Advance Gate format also offered.
  - historical daily data claimed back to 1374; default adjusted and raw series switch available in chart; downloadable history is free after login, with a fair-use daily file-download cap.
  - no public API or bulk all-symbol export was documented in the reviewed pages. Thus FZTA is currently a credible manual OHLCV sample/history source, not a fully automated provider.
  - The vendor explicitly warns OHLCV alone does not model commission, slippage, spreads or liquidity; use these in backtests.
  - Source pages: https://fzta.trade/faq, https://fzta.trade/market-data, https://fzta.trade/iran-stock-trading-assistant.
- Important Tindex documentation correction: current developer reference says 9 public endpoints and documents indicators/boards, with stock slug instructions referring to stocks/by-category/stock-energy, but does not include stock screener/history endpoints in the 9-endpoint list. The indicator category has only 6 rows (indices/energy), and its OHLC series is explicitly not full raw stock history; it caps at 100 days. Prior authenticated stock screener request returned 410. Treat Tindex as not suitable for stock OHLCV production unless provider gives a currently supported route.
- User's branch feature/investor-ready-multihorizon-report had a diagnostic workflow shell heredoc bug. Initial run 51916379964 failed at the shell step due heredoc terminator indentation, before network acquisition. Unit tests on that commit passed 200 tests (51916380014).
- Fixed .github/workflows/full-universe-scanner-diagnostic.yml on the feature branch in commits fdb1ed66e8991d7070f2ef713f2e7e53d4d59460 and 077af7e3a8a5e3c3b6e31c7e2a09f437201f2ebc: aligned shell heredoc terminator and Python body. The follow-up run 51917019029 exposed the second indentation issue (Python IndentationError); latest run 51917162663 tests the corrected script and is pending at this checkpoint. Regression run 51917162713 is also pending. Do not merge this feature branch based on a diagnostic-only run; wait for green tests and inspect whether TSETMC acquisition fails for the known network reason.
- Main branch has not received feature-branch scanner changes. No full-market production scan was run. No score weights or winner-research logic changed.
- Next: poll runs 51917162663 and 51917162713; if syntax passes and TSETMC probe runs, record actual endpoint result. If it confirms the known route block, do not keep retrying; continue with a manual FZTA CSV pilot only after user supplies one exported sample (no login credentials), then validate headers/date/price units/adjustment/duplicates/gaps. This sample can validate parser compatibility but cannot establish full-universe automation.
## Live-session verification and provider re-assessment (2026-12-26)

- User confirmed Tehran market is open. Corrected diagnostic workflow on feature branch ran at 2026-12-26 07:45:42 UTC (~11:15 Asia/Tehran) and reached the MarketWatch request, then failed with `requests.exceptions.ConnectTimeout` to `cdn.tsetmc.com:443` (connect timeout 5s). Thus this specific failure occurred during the trading session; market closure is not its cause. Run: 51917162663; job 160515646310; artifact 17899713660.
- The diagnostic's shell/heredoc syntax is now corrected; failure is a real upstream TCP connection timeout. Feature-branch regression suite run 51917162713 passed. Do not merge this diagnostic workflow/feature branch into main solely on this evidence; no production fix was obtained.
- Latest Quantio public adapter pages show TSETMC feed is sourced from the same `cdn.tsetmc.com/api/*` upstream and dataset latest dates shown as 2026-12-14 despite pages being crawled recently; this makes it neither an independent upstream nor proof of live intraday availability. Its published tools may be useful for normalized EOD research only after freshness tests and free-tier/schema validation. Do not use it to bypass the same source restriction.
- FZTA FAQ currently claims live price feed and free historical CSV download after login, but its Iran stock data is daily/weekly only. It says >4,800 symbols including related markets/instruments, not a proven 700 ordinary common-stock universe. No public API or unattended bulk export is documented. Best candidate for manual history CSV pilot; not a verified automated live feed.
- Current live-market requirement: scanner must distinguish live intraday snapshot from last completed daily candle. Never label FZTA daily/weekly bars or Quantio stale EOD snapshots as live quotes. Any provider acceptance requires observed timestamps during open session, coverage, identity mapping, adjustment mode, OHLCV validation and 3-session repeated checks.
- No new production adapter, score changes, PR merge, or full production scan performed. Next: get a single FZTA daily CSV sample from user (never request credentials), validate parser and units; separately ask FZTA/Quantio/Tindex provider support for documented API/bulk automation terms. Preserve winner-feature research and require point-in-time universe plus transaction costs before changing weights.
## Current continuation — main workflow and Tindex API contradiction (2026-12-26)

- Main workflow run `51920424894` on commit `97f60db822bf56d2681217e34ba8a93f5b627195` failed again during MarketWatch acquisition. Job `160526122832`: `cdn.tsetmc.com:443` ConnectTimeout (5s); `cdn10.tsetmc.com` DNS NameResolutionError. No scanner outputs were produced; old investor report was explicitly marked stale. Run URL: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/51920424894.
- Route diagnostics run `51919861925`: Ubuntu and Windows probe jobs succeeded as diagnostic processes, macOS was cancelled; this means probe workflow completed on two OS, not that TSETMC routes succeeded. Run URL: https://github.com/smjamasebi-png/tehran-stock-scanner/actions/runs/51919861925.
- Re-read current official Tindex developer docs on 2026-12-26. They still claim 1,644 active Tehran tickers and say the stock slug list is at `/api/public/stocks/by-category/stock-energy`, but the same page calls its developer API a complete list of 9 endpoints and does not document any `/stocks/*` route, stock quote route, or stock-candles route with schema/parameters. The documented generic indicator candles endpoint is explicitly for indicators; the sample stock references do not provide an actual endpoint contract. This is a material docs inconsistency. Earlier authenticated request to `/api/public/stocks/by-category/stock-energy` returned HTTP 410. Therefore do not infer availability or production fitness from current text alone; request the exact currently supported paths, sample JSON, coverage by market/board, data timestamps, OHLCV history depth, adjustment and unit semantics from Tindex support.
- Tindex free tier currently documents 3 requests/minute and 300/day, with one active token. A paginated full-universe scan could exceed that if one request per instrument is needed. Any pilot must first establish batch endpoints and request budget; no token/account action taken.
- FZTA current FAQ confirms daily/weekly-only Iran equity candles, live feed on website, historical CSV download after login, and >4,800 Iran-related instruments. This still does not establish a public API, full common-stock universe list, or bulk automated export. It is suitable only as manual historical CSV pilot until more documented.
- Quantio public adapter documents the TSETMC CDN as upstream and EOD daily ingestion, so it is not an independent route for intraday/live scanner data.
- Preserve technical winner/loser research. Do not merge the feature diagnostic branch or alter scoring weights. Current data failure is confirmed in latest main run, not due market holiday. No full current report is valid.
- Next: contact Tindex support with the exact contradiction and ask for endpoint contract; inspect FZTA CSV sample when user uploads; if user wants free automated intraday coverage, investigate provider-supported API options and clearly label any costs. No paid integration or proxy workaround.
## 2026-12-27 live-session check and third-party provider restrictions

- User stated Tehran market is open. Feature-branch full-market diagnostic run `52075196453` executed at `2026-12-27T07:30:55Z` (~11:00 Tehran, during session) and failed at TSETMC `cdn.tsetmc.com:443` with `ConnectTimeout` (5s). This is a confirmed live-session failure, not a market-holiday artifact. Diagnostic workflow regression tests run `52075196449` passed. No output market data or investor report was generated by this diagnostic run. Do not merge this diagnostic branch to main based on the failure.
- Main route diagnostics run `52065588585` completed successfully as jobs on Ubuntu, Windows, macOS, but this means the probe scripts ran successfully, not that market endpoints were reachable. Ubuntu evidence: CDN MarketWatch, official `webgw.tse.ir`, new `api.tsetmc.com`, and legacy `old.tsetmc.com` all returned curl exit 28, HTTP 0, remote IP null, TCP 0, TLS 0, `transport_unreachable`. All three OS probe jobs concluded success; each OS artifact is available. The route evidence remains a source-network reachability failure.
- Same route run's Tindex provider probe: authentication HTTP 200; `/boards/market`, `/indicators/by-category/stock-energy`, and stock universe route all HTTP 410. The universe response says withdrawn from public API after repeated third-party abuse. Status `token_valid_stock_route_unavailable`; history not attempted. Tindex is not a viable stock-universe provider through these documented routes.
- Reviewed current Fundai developer and pricing terms: API gives 100 free credits only after verified mobile, live data at least 1 minute delayed; live whole-market API is 790,000 toman/month and Live Watchlist 290,000 toman/month. More importantly terms say data is for personal/internal use, no republishing or showing to others; automated or bulk collection by bots/AI agents is prohibited. Therefore Fundai cannot legally/contractually feed this automated GitHub scanner, even on trial/free credits. Exclude from production integration. Source: https://fundai.ir/en/developers, https://fundai.ir/en/packages.
- Reviewed StreamData public API docs: requires provider-issued token; REST getLive supports one symbol per request; REST 60 requests/minute and 5 WebSocket connections are advertised; no free quota or pricing was confirmed on public docs. Its Tehran stock landing page claims coverage of Bourse/Farabourse and multiple instruments, but no verified bulk-market endpoint/schema or free terms found. Candidate only pending written answer on free tier, bulk symbols, history, units, licensing and uptime. Do not request or store user credentials.
- Reviewed community `tsetmc-mcp`: it wraps the same TSETMC web endpoints and reports network blocking on some networks; not an independent upstream and cannot fix GitHub runner egress. It also notes rial units, up to 15s local cache and incomplete features (no adjusted prices, no Jalali dates). Not a production source replacement.
- No PR merge, source adapter, or live score change made. Keep winner/loser research in scope. Current route is blocked on GitHub-hosted runners during open market. No production scan/report should be presented as current until source validation passes. Next: get written free-tier/API/usage answer from StreamData; if no genuinely free licensed bulk feed exists, use a user-supplied FZTA CSV only as manual historical pilot, not automated live feed. Preserve zero-budget constraint and do not use proxy/relay or Fundai data for automated collection.
## 2026-12-29 follow-up — scheduled failures, timing caveat, StreamData API audit

- Main scheduled run `52577327844` failed in `get_market_watch` at `scanner.py:1402` / `data/market_data.py:212`. `cdn.tsetmc.com` timed out at TCP connect (5s); `cdn10.tsetmc.com` failed DNS resolution. Run log timestamp: 2026-12-29 17:41–17:42 UTC (~21:11–21:12 Tehran). This was AFTER Tehran market hours, so this run confirms persistent network failure but must NOT be described as a live-session test. Previous feature-branch diagnostic `52075196453` on 2026-12-27 ~11:00 Tehran remains the evidence that TSETMC failed during open market.
- Main scheduled run `52557621911` also failed, with 3-file artifact only (market3 metadata cache, runtime telemetry, scan_progress); no valid current quotes, ranking, or investor PDF. Existing latest report release is marked STALE/NOT CURRENT by workflow. Do not present prior PDF as current.
- Route diagnostics run `52557396090` had Ubuntu/macOS/Windows jobs all completed successfully as diagnostic processes. The Ubuntu Tindex probe confirms token authentication succeeded but stock-universe endpoint returned HTTP 410 with withdrawal message; no history query attempted. This is not a successful market-data connection.
- New StreamData documentation audit: live REST `getLive` requires one `symbol` per request; historical `history` requires symbol, resolution, from/to/countback; advertised limits 60 live REST requests/min, 30 history requests/min, 5 simultaneous WebSocket connections and up to 10 symbols per WebSocket. However its FAQ's valid-symbol examples enumerate FX/metals/indices/crypto and do not give a Tehran-stock symbol catalogue, bulk-market snapshot endpoint, price unit, historical coverage depth, adjustment semantics, explicit free quota, or public tariff. Marketing pages claim Tehran Bourse/Farabourse coverage but the developer contract does not prove it. Treat as unverified candidate; request written confirmation and do not build production adapter or pay until coverage/terms/price semantics are clear. Sources: https://streamdata.ir/api, https://streamdata.ir/terms, https://streamdata.ir/contact.
- Quantio remains unsuitable for live fallback because it ingests same TSETMC CDN and EOD daily. Tindex stock route withdrawn (410). FZTA remains daily/weekly manual CSV history candidate only. Fundai not used due paid/contract restrictions. No proxies, unauthorized relays, BrsApi, or paid services.
- Technical winner research stays unchanged. Existing research is descriptive and uses chronological test boundaries; do not alter live score weights or label score as win probability. Full scanner still lacks current data; no valid investor report produced.
- Next: ask StreamData support (without providing user secrets) for written answers: Iranian stock symbol-list endpoint or downloadable universe, bulk quotes/WebSocket subscription limits, exchange/board coverage incl. base market, exact units (rial/toman), timestamp and session freshness, history depth/adjustment/corporate actions, rate limits and free quota/pricing, uptime/SLA and automated use/redistribution rights. Only proceed to a minimal diagnostic adapter after explicit zero-cost/usage approval. For a live TSETMC test, schedule/trigger during Tehran session; do not use post-close scheduled run as proof of live access.
## 2026-12-29 — Official TSE Database portal discovery and runner reachability

- Discovered official Tehran Stock Exchange historical database portal: https://www.tse.ir/tsedb/main-page. Tehran Stock Exchange's data director publicly stated at its launch that the raw-market database is free for public use with 100-variable extraction panels; examples include 2 variables (closing price and last trade price) for 50 symbols over 17 years, and other selections in 100-variable batches. The portal offers 2,300+ variables across six categories and market/symbol/industry/broker/region levels according to the exchange communications relayed publicly. This is a strong candidate for historical research and winner-feature backtesting, but not a proven live quote API or automated bulk API. Source: Tasnim article dated 29 Aban 1405 and official TSE communications relayed on LinkedIn/market channels.
- Important live runner diagnostic: `Market Data Route Diagnostics` run `52557396090`, 2026-12-29 ~19:27 Tehran (post-market), tested the official portal on Ubuntu, Windows and macOS. All three returned curl exit 28, HTTP 0, remote IP null, DNS resolved, TCP/TLS 0, 10s connection timeout. Thus GitHub-hosted runners cannot currently reach `www.tse.ir` either. This is not a market-data payload/schema result and does not establish that the portal is unavailable to users in Iran/mobile browsers.
- The same run shows FZTA public landing pages reachable from Ubuntu runner: `/market-data` HTTP 200 (182,753 bytes), `/data` HTTP 200 (87,675 bytes), with DNS/TCP/TLS successful. This proves only HTML landing-page reachability, not that authenticated CSV downloads or bulk history endpoints are accessible automatically. No credentials were used.
- TSE portal browser opening through web tool also failed. Therefore, immediate viable route is user-assisted one-time manual historical export from official TSE portal if it opens in user's browser, then validate CSV locally and use it to seed winner-feature research. Do not promise unattended ingestion or intraday data from this portal yet.
- Keep StreamData unverified due token, per-symbol REST, no documented Iranian symbol catalogue/free quota; Tindex stock route withdrawn (410); Fundai not used due paid/contract restrictions; Quantio same TSETMC upstream; FZTA history manual candidate. No paid integration/proxy/BrsApi.
- No scanner production code, live scoring weights, or current report changed. Do not merge unrelated options PR #54. Preserve separate options project boundary.
- Next: user can open https://www.tse.ir/tsedb/main-page on phone/browser, select historical stock prices/closing price/last transaction and export small CSV (one or two symbols enough for parser pilot; preferably 50 symbols × 2 variables if manageable). No credentials should be sent. If accessible, upload file here. Then implement CSV import and expand to batches only after verifying field definitions, Jalali dates, rial/toman, raw/adjusted status, missing values and symbol IDs.