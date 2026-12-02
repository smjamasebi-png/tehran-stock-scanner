"""Build a compact, reproducible archive bundle from scanner reports.

Only text-based report outputs are included. Chart PNGs, raw market payloads,
logs, credentials, and transient progress files are deliberately excluded.
"""
from __future__ import annotations

import argparse
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ALLOWED_SUFFIXES = {".csv", ".json", ".md"}
EXCLUDED_NAMES = {"scan_progress.json"}
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TOTAL_BYTES = 20 * 1024 * 1024


def build_archive(reports_dir: str | Path, output_path: str | Path,
                  run_id: str = "", commit_sha: str = "") -> dict:
    root = Path(reports_dir).resolve()
    output = Path(output_path).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"reports directory not found: {root}")
    output.parent.mkdir(parents=True, exist_ok=True)

    selected = []
    total = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(root)
        if path.name in EXCLUDED_NAMES or path.suffix.lower() not in ALLOWED_SUFFIXES:
            continue
        size = path.stat().st_size
        if size <= 0 or size > MAX_FILE_BYTES:
            continue
        if total + size > MAX_TOTAL_BYTES:
            continue
        selected.append((path, relative.as_posix(), size))
        total += size

    if not selected:
        raise ValueError("no eligible report files found to archive")

    metadata = {
        "schema_version": 1,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "run_id": str(run_id),
        "source_commit": str(commit_sha),
        "files_count": len(selected),
        "uncompressed_bytes": total,
        "excluded": [
            "PNG/chart images", "raw API payloads", "logs",
            "scan_progress.json", "empty files", "files over size limits",
        ],
        "files": [
            {"path": relative, "bytes": size}
            for _, relative, size in selected
        ],
    }

    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as archive:
        archive.writestr(
            "archive_metadata.json",
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        )
        for path, relative, _ in selected:
            archive.write(path, arcname=f"reports/{relative}")

    with zipfile.ZipFile(output, "r") as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise RuntimeError(f"archive integrity check failed: {bad_member}")

    metadata["archive_bytes"] = output.stat().st_size
    metadata["archive_path"] = str(output)
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reports-dir", default="reports")
    parser.add_argument("--output", required=True)
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    parser.add_argument("--commit-sha", default=os.environ.get("GITHUB_SHA", ""))
    args = parser.parse_args()
    result = build_archive(args.reports_dir, args.output, args.run_id, args.commit_sha)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
