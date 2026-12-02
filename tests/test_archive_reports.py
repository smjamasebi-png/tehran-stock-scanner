import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.archive_reports import build_archive


class ReportArchiveTests(unittest.TestCase):
    def test_archives_compact_text_reports_and_excludes_images_and_progress(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "reports"
            (root / "charts" / "stocks").mkdir(parents=True)
            (root / "scan_summary.json").write_text('{"errors": 0}', encoding="utf-8")
            (root / "top_20_stocks.csv").write_text("symbol,score\nAAA,90\n", encoding="utf-8")
            (root / "scan_progress.json").write_text('{"stage": "live"}', encoding="utf-8")
            (root / "charts" / "stocks" / "chart_manifest.json").write_text(
                '{"charts_validated": 1}', encoding="utf-8"
            )
            (root / "charts" / "stocks" / "AAA.png").write_bytes(b"image-bytes")
            output = Path(directory) / "archive.zip"

            result = build_archive(root, output, "123", "abc123")

            self.assertEqual(result["files_count"], 3)
            with zipfile.ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                names = set(archive.namelist())
                self.assertIn("reports/scan_summary.json", names)
                self.assertIn("reports/top_20_stocks.csv", names)
                self.assertIn("reports/charts/stocks/chart_manifest.json", names)
                self.assertFalse(any(name.endswith(".png") for name in names))
                self.assertFalse(any("scan_progress" in name for name in names))
                metadata = json.loads(archive.read("archive_metadata.json"))
                self.assertEqual(metadata["run_id"], "123")
                self.assertEqual(metadata["source_commit"], "abc123")

    def test_fails_when_no_eligible_reports_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "reports"
            root.mkdir()
            (root / "scan_progress.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "no eligible report files"):
                build_archive(root, Path(directory) / "empty.zip")

    def test_fails_when_reports_directory_is_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                build_archive(Path(directory) / "missing", Path(directory) / "out.zip")


if __name__ == "__main__":
    unittest.main()
