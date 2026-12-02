"""Build, validate, append, and restore compact long-term scan snapshots.

The archive contains selected report fields only; raw API payloads, credentials,
logs, temporary files, and chart images are deliberately excluded.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STOCK_FIELDS = (
    "rank", "symbol", "ins_code", "date", "close", "score",
    "technical_score", "signal_quality_score", "signal_quality_label",
    "pullback_entry_low", "pullback_entry_high", "pullback_stop_loss",
    "pullback_target_1_zone_low", "pullback_target_1_zone_high",
    "breakout_trigger", "breakout_retest_zone_low", "breakout_retest_zone_high",
    "breakout_stop_loss", "breakout_target_1_zone_low", "breakout_target_1_zone_high",
    "breakout_target_2_zone_low", "breakout_target_2_zone_high",
    "pullback_entry_status", "breakout_status", "fundamental_status",
    "volume_audit_status", "block_trade_status", "corporate_actions_status",
)
FUND_FIELDS = (
    "symbol", "ins_code", "score", "rating", "fund_category", "date", "close",
    "return_20d_pct", "return_60d_pct", "annualized_volatility_pct",
    "max_drawdown_60d_pct", "median_turnover_20d", "nav_status",
)
PLAN_FIELDS = (
    "rank", "symbol", "close", "technical_score", "signal_quality_score",
    "entry_low", "entry_high", "breakout_trigger", "stop_loss",
    "target1_low", "target1_high", "target2_low", "target2_high",
    "rr_target1", "rr_target2", "support20", "resistance20",
    "entry_status", "volume_audit_status",
)
NO_ENTRY_FIELDS = (
    "rank", "symbol", "ins_code", "date", "close", "score",
    "technical_score", "signal_quality_score", "rating",
    "pullback_entry_status", "breakout_status", "volume_audit_status",
    "block_trade_status", "corporate_actions_status",
)
TAL_FIELDS = ("symbol", "ins_code", "marketwatch_price_status", "scanner_treatment")
DEFAULT_MAX_SEGMENT_BYTES = 5 * 1024 * 1024
DEFAULT_MAX_ARCHIVE_BYTES = 500 * 1024 * 1024
ARCHIVE_WARNING_BYTES = 300 * 1024 * 1024


def _read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid JSON report {path.name}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"report {path.name} must contain a JSON object")
    return value


def _read_csv(path: Path, fields: tuple[str, ...]) -> list[dict]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [{key: row.get(key, "") for key in fields if key in (reader.fieldnames or [])}
                for row in reader]


def _report_inventory(root: Path) -> dict:
    expected = (
        "scan_summary.json", "fund_summary.json", "investor_report.json",
        "top_20_stocks.csv", "ready_for_entry_review_10.csv", "no_entry_10.csv",
        "investor_trade_plans.csv", "fund_candidates.csv", "tal_instrument_audit.csv",
    )
    inventory = {}
    for name in expected:
        path = root / name
        if not path.is_file():
            inventory[name] = {"status": "missing", "bytes": 0}
            continue
        size = path.stat().st_size
        entry = {"status": "ok" if size else "empty", "bytes": size}
        if path.suffix.lower() == ".csv" and size:
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                entry["rows"] = max(sum(1 for _ in handle) - 1, 0)
        inventory[name] = entry
    return inventory


def build_snapshot(reports_dir: str | Path, run_id: str = "",
                   commit_sha: str = "", event: str = "") -> dict:
    root = Path(reports_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"reports directory not found: {root}")

    if not (root / "scan_summary.json").is_file():
        raise ValueError("required scan_summary.json is missing; refusing to archive an incomplete scan")
    scan = _read_json(root / "scan_summary.json")
    funds = _read_json(root / "fund_summary.json")
    investor = _read_json(root / "investor_report.json")
    inventory = _report_inventory(root)
    missing_reports = [name for name, item in inventory.items() if item["status"] == "missing"]
    empty_reports = [name for name, item in inventory.items() if item["status"] == "empty"]

    candidate_counts = scan.get("candidate_lists", {})
    if isinstance(candidate_counts, dict):
        candidate_counts = candidate_counts.get("counts", candidate_counts)

    fund_candidates = _read_csv(root / "fund_candidates.csv", FUND_FIELDS)
    return {
        "schema_version": 1,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "run_id": str(run_id),
        "event": str(event),
        "source_commit": str(commit_sha),
        "market": {
            key: scan.get(key) for key in (
                "generated_at_utc", "market_instruments", "scored_symbols",
                "strong_symbols", "watch_symbols", "insufficient_history", "errors",
            ) if key in scan
        },
        "candidate_counts": candidate_counts,
        "report_inventory": inventory,
        "missing_reports": missing_reports,
        "empty_reports": empty_reports,
        "stock_candidates": _read_csv(root / "top_20_stocks.csv", STOCK_FIELDS),
        "ready_for_entry_review": _read_csv(root / "ready_for_entry_review_10.csv", STOCK_FIELDS),
        "no_entry_candidates": _read_csv(root / "no_entry_10.csv", NO_ENTRY_FIELDS),
        "investor_trade_plans": _read_csv(root / "investor_trade_plans.csv", PLAN_FIELDS),
        "funds": {
            key: funds.get(key) for key in (
                "generated_at_utc", "fund_units_scanned", "funds_scored",
                "strong_funds", "watch_funds", "insufficient_data", "errors", "nav_status",
            ) if key in funds
        },
        "fund_candidates": fund_candidates,
        "investor_report": {
            key: investor.get(key) for key in (
                "candidate_count", "charts_validated", "charts_expected",
                "chart_missing", "chart_errors", "limitations", "elliott_note",
            ) if key in investor
        },
        "tal_audit": _read_csv(root / "tal_instrument_audit.csv", TAL_FIELDS),
        "data_quality_notes": {
            "codal_ingestion": scan.get("codal_ingestion"),
            "stock_chart_history_recovery": scan.get("stock_chart_history_recovery"),
            "investor_chart_history_recovery": scan.get("investor_chart_history_recovery"),
            "fund_nav_status": funds.get("nav_status"),
        },
    }


def _validate_record(record: Any, source: str) -> dict:
    if not isinstance(record, dict):
        raise ValueError(f"{source}: record must be a JSON object")
    if record.get("schema_version") != 1:
        raise ValueError(f"{source}: unsupported or missing schema_version")
    if not str(record.get("run_id", "")).strip():
        raise ValueError(f"{source}: missing run_id")
    timestamp = record.get("captured_at_utc")
    if not isinstance(timestamp, str) or not timestamp.strip():
        raise ValueError(f"{source}: missing captured_at_utc")
    try:
        parsed_timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{source}: invalid captured_at_utc") from exc
    if parsed_timestamp.tzinfo is None:
        raise ValueError(f"{source}: captured_at_utc must include a timezone")
    return record


def _archive_records(archive_dir: Path) -> tuple[list[dict], list[Path]]:
    snapshots = archive_dir / "snapshots"
    files = sorted(snapshots.glob("*.jsonl")) if snapshots.exists() else []
    records: list[dict] = []
    seen: set[str] = set()
    for path in files:
        if path.is_symlink():
            raise ValueError(f"archive file must not be a symlink: {path.name}")
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    record = _validate_record(json.loads(line), f"{path.name}:{line_number}")
                except json.JSONDecodeError as exc:
                    raise ValueError(f"corrupt JSONL at {path.name}:{line_number}") from exc
                run_id = str(record["run_id"])
                if run_id in seen:
                    raise ValueError(f"duplicate run_id in archive: {run_id}")
                seen.add(run_id)
                records.append(record)
    return records, files


def verify_archive(archive_dir: str | Path) -> dict:
    root = Path(archive_dir)
    records, files = _archive_records(root)
    total_bytes = sum(path.stat().st_size for path in files)
    latest = max(records, key=lambda item: datetime.fromisoformat(
        item["captured_at_utc"].replace("Z", "+00:00"))) if records else None
    manifest_path = root / "LAST_UPDATED.json"
    if manifest_path.exists():
        manifest = _read_json(manifest_path)
        if manifest.get("schema_version") != 1:
            raise ValueError("archive manifest has unsupported schema_version")
        if manifest.get("records") != len(records):
            raise ValueError("archive manifest record count does not match JSONL data")
        if manifest.get("archive_bytes") != total_bytes:
            raise ValueError("archive manifest byte count does not match JSONL data")
        if latest and manifest.get("latest_run_id") != latest.get("run_id"):
            raise ValueError("archive manifest latest_run_id does not match JSONL data")
    return {
        "valid": True,
        "records": len(records),
        "files": len(files),
        "bytes": total_bytes,
        "warning": total_bytes >= ARCHIVE_WARNING_BYTES,
        "latest_run_id": latest["run_id"] if latest else None,
    }


def append_snapshot(snapshot_path: str | Path, archive_dir: str | Path,
                    max_segment_bytes: int = DEFAULT_MAX_SEGMENT_BYTES,
                    max_archive_bytes: int = DEFAULT_MAX_ARCHIVE_BYTES) -> dict:
    if max_segment_bytes < 1024:
        raise ValueError("max_segment_bytes must be at least 1024")
    if max_archive_bytes < max_segment_bytes:
        raise ValueError("max_archive_bytes must be at least max_segment_bytes")
    snapshot_file = Path(snapshot_path)
    try:
        incoming = _validate_record(
            json.loads(snapshot_file.read_text(encoding="utf-8")),
            snapshot_file.name,
        )
    except json.JSONDecodeError as exc:
        raise ValueError("snapshot is not valid JSON") from exc

    root = Path(archive_dir)
    root.mkdir(parents=True, exist_ok=True)
    records, files = _archive_records(root)
    incoming_id = str(incoming["run_id"])
    if any(str(record["run_id"]) == incoming_id for record in records):
        return {"appended": False, "duplicate": True, "run_id": incoming_id,
                "records": len(records)}

    timestamp = datetime.fromisoformat(incoming["captured_at_utc"].replace("Z", "+00:00"))
    month = timestamp.astimezone(timezone.utc).strftime("%Y-%m")
    snapshots = root / "snapshots"
    snapshots.mkdir(parents=True, exist_ok=True)
    base = snapshots / f"{month}.jsonl"
    month_files = sorted(snapshots.glob(f"{month}*.jsonl"))
    target = month_files[-1] if month_files else base
    line = (json.dumps(incoming, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
    line_bytes = line.encode("utf-8")
    if target.exists() and target.stat().st_size + len(line_bytes) > max_segment_bytes:
        index = 2
        while (snapshots / f"{month}.part-{index:04d}.jsonl").exists():
            index += 1
        target = snapshots / f"{month}.part-{index:04d}.jsonl"
    if len(line_bytes) > max_segment_bytes:
        raise ValueError("single snapshot exceeds max_segment_bytes")
    current_bytes = sum(path.stat().st_size for path in files)
    if current_bytes + len(line_bytes) > max_archive_bytes:
        raise ValueError(
            f"archive size limit reached ({current_bytes} + {len(line_bytes)} > "
            f"{max_archive_bytes} bytes); existing archive was left unchanged"
        )

    # Rewrite the small bounded segment atomically so an interrupted runner
    # cannot leave a half-written JSONL line in the durable archive.
    existing = target.read_bytes() if target.exists() else b""
    temporary_segment = target.with_suffix(target.suffix + ".tmp")
    with temporary_segment.open("wb") as handle:
        handle.write(existing)
        handle.write(line_bytes)
        handle.flush()
        os.fsync(handle.fileno())
    temporary_segment.replace(target)

    updated_records, updated_files = _archive_records(root)
    latest = max(updated_records, key=lambda item: datetime.fromisoformat(
        item["captured_at_utc"].replace("Z", "+00:00")))
    manifest = {
        "schema_version": 1,
        "last_updated_utc": datetime.now(timezone.utc).isoformat(),
        "latest_run_id": latest["run_id"],
        "records": len(updated_records),
        "segments": len(updated_files),
        "archive_bytes": sum(path.stat().st_size for path in updated_files),
    }
    manifest_path = root / "LAST_UPDATED.json"
    temporary = manifest_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(manifest_path)
    return {"appended": True, "duplicate": False, "run_id": incoming_id,
            "file": str(target.relative_to(root)),
            "warning": manifest["archive_bytes"] >= ARCHIVE_WARNING_BYTES, **manifest}


def restore_latest(archive_dir: str | Path, output: str | Path) -> dict:
    records, _ = _archive_records(Path(archive_dir))
    if not records:
        raise ValueError("archive contains no snapshots to restore")
    latest = max(records, key=lambda item: item["captured_at_utc"])
    destination = Path(output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(json.dumps(latest, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                         encoding="utf-8")
    temporary.replace(destination)
    return {"restored": True, "run_id": latest["run_id"], "output": str(destination)}


def write_snapshot(reports_dir: str | Path, output: str | Path,
                   run_id: str = "", commit_sha: str = "", event: str = "") -> dict:
    snapshot = build_snapshot(reports_dir, run_id, commit_sha, event)
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return {"output": str(target), "bytes": target.stat().st_size,
            "stock_candidates": len(snapshot["stock_candidates"]),
            "fund_candidates": len(snapshot["fund_candidates"]),
            "run_id": snapshot["run_id"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("--reports-dir", default="reports")
    build.add_argument("--output", required=True)
    build.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    build.add_argument("--commit-sha", default=os.environ.get("GITHUB_SHA", ""))
    build.add_argument("--event", default=os.environ.get("GITHUB_EVENT_NAME", ""))
    append = sub.add_parser("append")
    append.add_argument("--snapshot", required=True)
    append.add_argument("--archive-dir", required=True)
    append.add_argument("--max-segment-bytes", type=int, default=DEFAULT_MAX_SEGMENT_BYTES)
    append.add_argument("--max-archive-bytes", type=int, default=DEFAULT_MAX_ARCHIVE_BYTES)
    verify = sub.add_parser("verify")
    verify.add_argument("--archive-dir", required=True)
    restore = sub.add_parser("restore")
    restore.add_argument("--archive-dir", required=True)
    restore.add_argument("--output", required=True)
    args = parser.parse_args()

    if args.command == "build":
        result = write_snapshot(args.reports_dir, args.output, args.run_id,
                                args.commit_sha, args.event)
    elif args.command == "append":
        result = append_snapshot(args.snapshot, args.archive_dir, args.max_segment_bytes,
                                 args.max_archive_bytes)
    elif args.command == "verify":
        result = verify_archive(args.archive_dir)
    else:
        result = restore_latest(args.archive_dir, args.output)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
