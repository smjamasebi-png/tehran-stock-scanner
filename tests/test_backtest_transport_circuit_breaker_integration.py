import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from requests import ConnectTimeout

import run_backtest


class BacktestTransportCircuitBreakerIntegrationTests(unittest.TestCase):
    def test_repeated_history_transport_failures_stop_before_all_candidates(self):
        with tempfile.TemporaryDirectory() as directory:
            report_dir = Path(directory)
            pd.DataFrame([
                {"symbol": f"نماد{i}", "ins_code": str(1000 + i), "industry_code": "01"}
                for i in range(10)
            ]).to_csv(report_dir / "backtest_candidates.csv", index=False, encoding="utf-8-sig")

            with (
                patch.object(run_backtest, "REPORT_DIR", report_dir),
                patch.object(
                    run_backtest,
                    "get_corporate_action_events",
                    return_value={"status": "unavailable", "events_by_ins_code": {}},
                ),
                patch.object(run_backtest, "get_index_history", return_value=pd.DataFrame()),
                patch.object(run_backtest, "get_daily_history", side_effect=ConnectTimeout("TSETMC unavailable")) as history,
                patch.object(run_backtest, "_write_checkpoint"),
                patch.object(
                    run_backtest,
                    "simulate_long_only_portfolio",
                    return_value={"summary": [], "equity_curves": [], "trades": [], "audit": {}},
                ),
            ):
                result = run_backtest.run_market_backtest(
                    max_per_universe=0,
                    lookback=500,
                    max_consecutive_transport_failures=3,
                )

            self.assertEqual(history.call_count, 3)
            self.assertEqual(result["status"], "partial_data_source_unavailable")
            self.assertTrue(result["data_source_circuit_breaker"]["triggered"])
            self.assertEqual(result["data_source_circuit_breaker"]["threshold"], 3)
            self.assertEqual(result["data_source_circuit_breaker"]["consecutive_transport_failures"], 3)
            self.assertEqual(result["data_source_circuit_breaker"]["skipped_instrument_count"], 7)
            self.assertTrue(
                result["data_source_circuit_breaker"]["partial_results_are_not_valid_for_score_governance"]
            )
            self.assertEqual(len(result["errors"]), 3)


if __name__ == "__main__":
    unittest.main()
