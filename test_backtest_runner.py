import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from requests import ConnectTimeout, ConnectionError, HTTPError

from run_backtest import (_select_universe, _json_safe, DEFAULT_LOOKBACK, DEFAULT_ROUND_TRIP_COST_BPS,
                          DEFAULT_MAX_DAILY_PARTICIPATION, DEFAULT_POSITION_ADV_FRACTION,
                          DEFAULT_MAX_CONSECUTIVE_TRANSPORT_FAILURES,
                          ConsecutiveTransportFailureCircuitBreaker, _write_checkpoint)


class BacktestRunnerTests(unittest.TestCase):
    def test_transport_circuit_breaker_stops_after_bounded_consecutive_failures(self):
        breaker = ConsecutiveTransportFailureCircuitBreaker(threshold=3)
        self.assertFalse(breaker.record_failure(ConnectTimeout("timeout 1")))
        self.assertFalse(breaker.record_failure(ConnectionError("network 2")))
        self.assertTrue(breaker.record_failure(ConnectTimeout("timeout 3")))
        self.assertEqual(breaker.consecutive_failures, 3)

    def test_transport_circuit_breaker_resets_after_success(self):
        breaker = ConsecutiveTransportFailureCircuitBreaker(threshold=2)
        self.assertFalse(breaker.record_failure(ConnectTimeout("timeout")))
        breaker.record_success()
        self.assertEqual(breaker.consecutive_failures, 0)
        self.assertFalse(breaker.record_failure(ConnectTimeout("timeout again")))

    def test_non_transport_errors_do_not_open_transport_circuit_breaker(self):
        breaker = ConsecutiveTransportFailureCircuitBreaker(threshold=1)
        self.assertFalse(breaker.record_failure(ValueError("bad payload")))
        self.assertEqual(breaker.consecutive_failures, 0)


    def test_default_backtest_lookback_supports_120_session_horizon(self):
        self.assertEqual(DEFAULT_LOOKBACK, 500)
        self.assertGreaterEqual(DEFAULT_LOOKBACK, 120 + 120)

    def test_default_transport_circuit_breaker_is_conservative(self):
        self.assertEqual(DEFAULT_MAX_CONSECUTIVE_TRANSPORT_FAILURES, 5)

    def test_default_cost_is_nonzero_research_stress_assumption(self):
        self.assertEqual(DEFAULT_ROUND_TRIP_COST_BPS, 100)

    def test_default_liquidity_assumptions_are_explicit_and_conservative(self):
        self.assertEqual(DEFAULT_MAX_DAILY_PARTICIPATION, 0.01)
        self.assertEqual(DEFAULT_POSITION_ADV_FRACTION, 0.01)

    def test_select_universe_deduplicates_and_limits(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "shortlist.csv"
            pd.DataFrame([
                {"symbol": "AAA", "ins_code": "1"},
                {"symbol": "BBB", "ins_code": "2"},
                {"symbol": "AAA_DUP", "ins_code": "1"},
                {"symbol": "NO_CODE", "ins_code": ""},
            ]).to_csv(path, index=False)
            rows = _select_universe(path, 2)
            self.assertEqual([x["ins_code"] for x in rows], ["1", "2"])

    def test_select_universe_zero_means_all(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "shortlist.csv"
            pd.DataFrame([
                {"symbol": "AAA", "ins_code": "1"},
                {"symbol": "BBB", "ins_code": "2"},
            ]).to_csv(path, index=False)
            self.assertEqual(len(_select_universe(path, 0)), 2)

    def test_json_safe_converts_non_finite(self):
        self.assertIsNone(_json_safe(float("nan")))
        self.assertEqual(_json_safe({"x": [1, 2]}), {"x": [1, 2]})

    def test_checkpoint_writer_records_progress_and_can_be_finalized(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("run_backtest.REPORT_DIR", Path(directory)):
                _write_checkpoint(4, 10, 0.0, [], [], [], [], [], [])
                checkpoint = Path(directory) / "backtest_checkpoint.json"
                payload = __import__("json").loads(checkpoint.read_text(encoding="utf-8"))
                self.assertEqual(payload["status"], "in_progress")
                self.assertEqual(payload["processed_instruments"], 4)
                self.assertEqual(payload["total_instruments"], 10)


if __name__ == "__main__":
    unittest.main()
