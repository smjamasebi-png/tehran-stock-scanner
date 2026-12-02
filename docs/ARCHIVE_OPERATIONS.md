# Compact history archive operations

## What is retained

Successful full scans produce one selected-field JSON snapshot. The archive intentionally excludes raw API responses, credentials, temporary progress files, verbose logs, and chart images. Full diagnostic reports and charts remain in the GitHub Actions artifact for 90 days (subject to the repository retention limit).

The long-term archive lives on the separate `history-archive` branch:
- `snapshots/YYYY-MM.jsonl` is the first segment for a UTC month.
- If a segment reaches 5 MiB, new records roll into `snapshots/YYYY-MM.part-0002.jsonl`, then the next numbered segment.
- `LAST_UPDATED.json` records the latest run ID, record count, segment count, and total JSONL bytes.
- The active JSONL snapshot tree has a 500 MiB safety ceiling; a warning is raised at 300 MiB. This limit measures the current JSONL files, not all historical Git objects. The workflow separately reads GitHub's repository-size metadata and warns at approximately 500,000 KiB. These are guardrails, not unlimited retention. Review and export/compress older history before approaching either threshold.

## Integrity and duplicate protection

Before each append, the archive tool parses every JSONL record, checks schema version and required metadata, and rejects malformed lines or duplicate run IDs. Appending an already archived run is idempotent. It also checks the manifest against actual record and byte counts. Each bounded JSONL segment is rewritten through a temporary file and atomically replaced, then the manifest is atomically replaced. Temporary files left by an interrupted write are not treated as valid archive segments. Snapshot construction requires the main scan summary and records the presence, size, and row count of expected report files so missing or empty outputs are visible instead of silently appearing complete.

The workflow validates the archive before and after append, pushes only verified data, then clones the committed branch and repeats verification. It also restores the latest snapshot to a temporary file and parses it as JSON. The scan and archive jobs have separate outcomes: a failed archive is visible as a failed job without deleting or hiding the successful scan artifact.

## Recovery

To validate and restore the newest snapshot from a local checkout:

```bash
python scripts/archive_reports.py verify --archive-dir ./history-archive
python scripts/archive_reports.py restore --archive-dir ./history-archive --output ./recovered-latest-snapshot.json
```

To build a new compact snapshot from a completed reports directory:

```bash
python scripts/archive_reports.py build --reports-dir reports --output /tmp/scan-snapshot.json
```

To append locally (normally performed by GitHub Actions):

```bash
python scripts/archive_reports.py append --snapshot /tmp/scan-snapshot.json --archive-dir ./history-archive
```

If verification fails, do not append over the damaged archive. Preserve a copy, inspect the failing file and line, and restore only from a separately verified copy. Never silently skip malformed history.

## Operational checks

For each feature-branch workflow run, verify:
1. The scan job passed and its artifact exists.
2. The archive job passed independently.
3. The archive branch exists and the manifest record/byte counts agree with the JSONL files.
4. The post-push verification and latest-snapshot recovery step passed.
5. The reported archive size is below the warning threshold.

The scheduled workflow and manual `workflow_dispatch` entry remain enabled. A manual run is still available at any time from the GitHub Actions page. The current ChatGPT GitHub connection can inspect runs but cannot dispatch a workflow; a user must press **Run workflow** when an immediate run is required.

## Limits and caveats

- The 90-day artifact retention is temporary and subject to repository settings.
- The compact archive retains selected report fields, not complete charts or raw market feeds.
- The archive branch is separate from `main`; it does not change the scanner's published default branch.
- The 500 MiB guard stops further appends when the current JSONL tree reaches its ceiling rather than deleting old records. Git history can consume additional storage; the workflow separately monitors GitHub's reported repository size. Export/compress/rotate old history before reaching either warning threshold.
- A successful archive-format unit test is not a substitute for the first real GitHub Actions archive run and recovery check.
