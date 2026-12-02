import json
import tempfile
import unittest
from pathlib import Path

from scripts.archive_reports import (
    append_snapshot, restore_latest, verify_archive,
)


def record(run_id: str, captured_at: str, **extra) -> dict:
    return {
        "schema_version": 1,
        "run_id": run_id,
        "captured_at_utc": captured_at,
        "event": "workflow_dispatch",
        **extra,
    }


class ArchiveIntegrityTests(unittest.TestCase):
    def write_record(self, path: Path, value: dict) -> None:
        path.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")

    def test_append_verify_and_restore_latest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive"
            first = root / "first.json"
            second = root / "second.json"
            self.write_record(first, record("101", "2026-12-01T10:00:00+00:00", value=1))
            self.write_record(second, record("102", "2026-12-02T10:00:00+00:00", value=2))

            result1 = append_snapshot(first, archive)
            result2 = append_snapshot(second, archive)
            status = verify_archive(archive)
            restored = root / "restored.json"
            recovery = restore_latest(archive, restored)

            self.assertTrue(result1["appended"])
            self.assertTrue(result2["appended"])
            self.assertEqual(status["records"], 2)
            self.assertTrue(recovery["restored"])
            self.assertEqual(json.loads(restored.read_text())["run_id"], "102")

    def test_timezone_is_required_for_archive_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive"
            incoming = root / "snapshot.json"
            self.write_record(incoming, record("naive-time", "2026-12-01T10:00:00"))
            with self.assertRaisesRegex(ValueError, "must include a timezone"):
                append_snapshot(incoming, archive)
            self.assertEqual(verify_archive(archive)["records"], 0)

    def test_duplicate_run_id_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive"
            incoming = root / "snapshot.json"
            self.write_record(incoming, record("same-run", "2026-12-02T10:00:00+00:00"))
            self.assertTrue(append_snapshot(incoming, archive)["appended"])
            duplicate = append_snapshot(incoming, archive)
            self.assertTrue(duplicate["duplicate"])
            self.assertFalse(duplicate["appended"])
            self.assertEqual(verify_archive(archive)["records"], 1)

    def test_rolls_to_new_segment_at_size_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive"
            first, second = root / "one.json", root / "two.json"
            self.write_record(first, record("1", "2026-12-01T10:00:00+00:00", payload="x" * 650))
            self.write_record(second, record("2", "2026-12-02T10:00:00+00:00", payload="y" * 650))
            append_snapshot(first, archive, max_segment_bytes=1024)
            result = append_snapshot(second, archive, max_segment_bytes=1024)
            self.assertIn("part-0002.jsonl", result["file"])
            self.assertEqual(verify_archive(archive)["records"], 2)

    def test_corrupt_jsonl_is_rejected_not_silently_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "archive"
            snapshots = archive / "snapshots"
            snapshots.mkdir(parents=True)
            (snapshots / "2026-12.jsonl").write_text('{"run_id":\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "corrupt JSONL"):
                verify_archive(archive)

    def test_total_size_limit_preserves_existing_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive"
            first, second = root / "first.json", root / "second.json"
            self.write_record(first, record("large-1", "2026-12-01T10:00:00+00:00", payload="z" * 600))
            self.write_record(second, record("large-2", "2026-12-02T10:00:00+00:00", payload="y" * 600))
            append_snapshot(first, archive, max_segment_bytes=1024, max_archive_bytes=2048)
            with self.assertRaisesRegex(ValueError, "archive size limit reached"):
                append_snapshot(second, archive, max_segment_bytes=1024, max_archive_bytes=1024)
            self.assertEqual(verify_archive(archive)["records"], 1)

    def test_manifest_mismatch_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive"
            incoming = root / "snapshot.json"
            self.write_record(incoming, record("manifest-test", "2026-12-01T10:00:00+00:00"))
            append_snapshot(incoming, archive)
            manifest = archive / "LAST_UPDATED.json"
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["records"] = 999
            manifest.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "record count"):
                verify_archive(archive)

    def test_duplicate_run_id_already_in_archive_is_rejected_by_verifier(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "archive"
            snapshots = archive / "snapshots"
            snapshots.mkdir(parents=True)
            line = json.dumps(record("duplicate", "2026-12-01T10:00:00+00:00")) + "\n"
            (snapshots / "2026-12.jsonl").write_text(line + line, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate run_id"):
                verify_archive(archive)


if __name__ == "__main__":
    unittest.main()
