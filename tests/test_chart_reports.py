import tempfile
import unittest
from pathlib import Path

import pandas as pd
from PIL import Image

from data.chart_reports import recover_missing_chart_histories, render_symbol_chart, validate_png_file


def _history(rows=60):
    return pd.DataFrame({
        "close": [100.0 + index for index in range(rows)],
        "high": [101.0 + index for index in range(rows)],
        "low": [99.0 + index for index in range(rows)],
    })


class ChartHistoryRecoveryTests(unittest.TestCase):
    def test_recovers_only_missing_candidate_histories(self):
        cache = {"kept": _history()}
        calls = []

        def loader(code):
            calls.append(code)
            return _history()

        candidates = [
            {"symbol": "KEEP", "ins_code": "kept"},
            {"symbol": "NEW", "ins_code": "new"},
            {"symbol": "NEW duplicate", "ins_code": "new"},
        ]
        report = recover_missing_chart_histories(candidates, cache, loader)

        self.assertEqual(calls, ["new"])
        self.assertEqual(report["requested"], 1)
        self.assertEqual(report["attempted"], 1)
        self.assertEqual(report["recovered"], 1)
        self.assertIn("new", cache)

    def test_rejects_history_with_fewer_than_sixty_valid_closes(self):
        cache = {}
        report = recover_missing_chart_histories(
            [{"symbol": "SHORT", "ins_code": "short"}],
            cache,
            lambda code: _history(59),
        )
        self.assertEqual(report["recovered"], 0)
        self.assertEqual(report["unavailable"], 1)
        self.assertEqual(report["errors"][0]["reason"], "fewer_than_60_valid_closes")
        self.assertNotIn("short", cache)

    def test_records_loader_exception_without_stopping_other_candidates(self):
        cache = {}

        def loader(code):
            if code == "bad":
                raise TimeoutError("provider timeout")
            return _history()

        report = recover_missing_chart_histories(
            [
                {"symbol": "BAD", "ins_code": "bad"},
                {"symbol": "GOOD", "ins_code": "good"},
            ],
            cache,
            loader,
        )
        self.assertEqual(report["recovered"], 1)
        self.assertEqual(report["unavailable"], 1)
        self.assertIn("good", cache)
        self.assertIn("TimeoutError", report["errors"][0]["reason"])

    def test_enforces_recovery_attempt_limit(self):
        cache = {}
        calls = []
        report = recover_missing_chart_histories(
            [{"ins_code": str(index)} for index in range(4)],
            cache,
            lambda code: calls.append(code) or _history(),
            max_attempts=2,
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(report["attempted"], 2)
        self.assertEqual(report["recovered"], 2)
        self.assertEqual(report["unavailable"], 2)
        self.assertTrue(all(
            row["reason"] == "recovery_attempt_limit_reached"
            for row in report["errors"]
        ))


class PngValidationTests(unittest.TestCase):
    def test_rendered_standard_chart_embeds_validation_in_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            frame = _history(90)
            frame["date"] = pd.bdate_range("2026-01-01", periods=len(frame)).strftime("%Y%m%d")
            path = Path(directory) / "rendered.png"
            result = render_symbol_chart(frame, "TEST", "123", path)
            self.assertTrue(result["file_validation"]["valid"])
            self.assertEqual(result["file_validation"]["format"], "PNG")
            self.assertTrue(path.is_file())

    def test_accepts_png_signature_and_dimensions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chart.png"
            Image.new("RGB", (800, 600), "white").save(path, format="PNG")
            result = validate_png_file(path)
            self.assertTrue(result["valid"])
            self.assertEqual(result["width"], 800)
            self.assertEqual(result["height"], 600)

    def test_rejects_invalid_png_signature(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.png"
            path.write_bytes(b"not-a-png" + b"0" * 2048)
            with self.assertRaisesRegex(ValueError, "invalid_png_signature"):
                validate_png_file(path)

    def test_rejects_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "chart_file_missing"):
                validate_png_file(Path(directory) / "missing.png")


if __name__ == "__main__":
    unittest.main()
