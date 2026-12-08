import unittest

import pandas as pd

from data.portfolio_backtest import simulate_long_only_portfolio


def trade(
    symbol="AAA",
    code="1",
    sector="10",
    direction="bullish",
    confidence=0.8,
    entry_date=20260102,
    exit_date=20260104,
    entry=100.0,
    stop=95.0,
    adv_shares=1000.0,
    gross=5.0,
    cost_bps=100.0,
):
    return {
        "instrument_type": "stock",
        "direction": direction,
        "entry_date": entry_date,
        "exit_date": exit_date,
        "staged_exit_date": exit_date,
        "entry_open": entry,
        "staged_exit_status": "completed",
        "staged_stop_price": stop,
        "liquidity_adjusted_gross_return_pct": gross,
        "round_trip_cost_bps": cost_bps,
        "liquidity_status": "audited",
        "liquidity_reference_position_shares": adv_shares,
        "symbol": symbol,
        "ins_code": code,
        "horizon_sessions": 5,
        "signal_confidence": confidence,
    }


def history(code, closes=None):
    closes = closes or [100, 100, 102, 105, 105]
    return pd.DataFrame({
        "date": [20260101, 20260102, 20260103, 20260104, 20260105],
        "close": closes,
    })


class LongOnlyPortfolioBacktestTests(unittest.TestCase):

    def test_portfolio_is_compared_with_point_in_time_benchmarks(self):
        benchmark = pd.DataFrame({
            "date": [20260101, 20260102, 20260103, 20260104, 20260105],
            "close": [100, 100, 105, 110, 110],
        })
        result = simulate_long_only_portfolio(
            pd.DataFrame([trade(gross=5.0, cost_bps=100.0)]),
            {"1": history("1")},
            {"1": "10"},
            {"tedpix": benchmark, "equal_weighted": benchmark},
            starting_capital=1000,
        )
        row = result["summary"][0]
        self.assertEqual(row["benchmark_status"], "available")
        self.assertAlmostEqual(row["tedpix_total_return_pct"], 10.0, places=4)
        self.assertAlmostEqual(row["excess_return_vs_tedpix_pct"], -9.2, places=4)
        self.assertIn("tedpix_equity", result["equity_curves"][0])

    def test_benchmark_without_a_prior_close_is_not_forward_filled(self):
        benchmark = pd.DataFrame({
            "date": [20260103, 20260104, 20260105],
            "close": [100, 105, 110],
        })
        result = simulate_long_only_portfolio(
            pd.DataFrame([trade()]),
            {"1": history("1")},
            {"1": "10"},
            {"tedpix": benchmark},
            starting_capital=1000,
        )
        row = result["summary"][0]
        self.assertEqual(row["benchmark_status"], "unavailable")
        self.assertIsNone(row["tedpix_total_return_pct"])

    def test_bearish_signals_are_never_treated_as_cash_short_positions(self):
        result = simulate_long_only_portfolio(
            pd.DataFrame([trade(direction="bearish")]),
            {"1": history("1")},
            {"1": "10"},
            starting_capital=1000,
        )
        self.assertEqual(result["status"], "no_eligible_bullish_trades")
        self.assertEqual(result["audit"]["bearish_rows_excluded_from_cash_portfolio"], 1)

    def test_cash_capital_and_costs_are_applied(self):
        result = simulate_long_only_portfolio(
            pd.DataFrame([trade(gross=5.0, cost_bps=100.0)]),
            {"1": history("1")},
            {"1": "10"},
            starting_capital=1000,
            max_positions=5,
            max_position_pct=0.20,
            risk_per_trade_pct=0.01,
            sector_cap_pct=0.40,
        )
        row = result["summary"][0]
        self.assertEqual(row["closed_positions"], 1)
        self.assertAlmostEqual(row["final_equity_marked"], 1008.0, places=2)
        self.assertAlmostEqual(result["trades"][0]["net_return_pct"], 4.0, places=4)

    def test_staged_fills_are_booked_on_their_actual_dates_and_costs_once(self):
        row = trade(gross=15.0, cost_bps=100.0)
        row["liquidity_adjusted_staged_fills"] = [
            {
                "date": 20260103,
                "kind": "target_2R",
                "planned_weight": 0.5,
                "filled_weight": 0.001,
                "daily_capacity_shares": 1.0,
                "price": 110.0,
            },
            {
                "date": 20260104,
                "kind": "target_3R",
                "planned_weight": 0.5,
                "filled_weight": 0.001,
                "daily_capacity_shares": 1.0,
                "price": 120.0,
            },
        ]
        result = simulate_long_only_portfolio(
            pd.DataFrame([row]),
            {"1": history("1")},
            {"1": "10"},
            starting_capital=1000,
        )
        curve = pd.DataFrame(result["equity_curves"]).set_index("date")
        closed = result["trades"][0]
        self.assertAlmostEqual(curve.loc[20260103, "cash"], 908.0, places=2)
        self.assertAlmostEqual(curve.loc[20260103, "market_value"], 102.0, places=2)
        self.assertAlmostEqual(curve.loc[20260104, "cash"], 1028.0, places=2)
        self.assertAlmostEqual(result["summary"][0]["final_equity_marked"], 1028.0, places=2)
        self.assertAlmostEqual(closed["net_pnl"], 28.0, places=2)
        self.assertAlmostEqual(closed["net_return_pct"], 14.0, places=4)
        self.assertEqual(closed["filled_exit_shares"], 2.0)

    def test_unfilled_staged_residual_returns_principal_without_profit_credit(self):
        row = trade(gross=10.0, cost_bps=100.0)
        row["liquidity_adjusted_staged_fills"] = [
            {
                "date": 20260103,
                "kind": "target_2R",
                "planned_weight": 0.8,
                "filled_weight": 0.0005,
                "daily_capacity_shares": 0.5,
                "price": 110.0,
            },
            {
                "date": 20260104,
                "kind": "target_3R",
                "planned_weight": 0.2,
                "filled_weight": 0.0004,
                "daily_capacity_shares": 0.5,
                "price": 120.0,
            },
        ]
        result = simulate_long_only_portfolio(
            pd.DataFrame([row]),
            {"1": history("1")},
            {"1": "10"},
            starting_capital=1000,
        )
        closed = result["trades"][0]
        self.assertAlmostEqual(closed["filled_exit_shares"], 0.9, places=6)
        self.assertAlmostEqual(closed["exit_value"], 213.0, places=2)
        self.assertAlmostEqual(closed["net_pnl"], 11.0, places=2)
        self.assertAlmostEqual(closed["net_return_pct"], 5.5, places=4)
        self.assertAlmostEqual(result["summary"][0]["final_equity_marked"], 1011.0, places=2)

    def test_sector_exposure_cap_blocks_excess_same_sector_positions(self):
        rows = [
            trade("AAA", "1", confidence=0.9, stop=95),
            trade("BBB", "2", confidence=0.8, stop=95),
            trade("CCC", "3", confidence=0.7, stop=95),
        ]
        histories = {
            str(i): history(str(i), closes=[100, 100, 100, 100, 100])
            for i in (1, 2, 3)
        }
        sectors = {str(i): "10" for i in (1, 2, 3)}
        result = simulate_long_only_portfolio(
            pd.DataFrame(rows), histories, sectors,
            starting_capital=1000,
            max_positions=5,
            max_position_pct=0.20,
            risk_per_trade_pct=0.01,
            sector_cap_pct=0.30,
        )
        row = result["summary"][0]
        self.assertEqual(row["max_simultaneous_positions"], 2)
        self.assertGreaterEqual(row["skipped_candidates"], 1)
        self.assertLessEqual(row["peak_sector_exposure_pct"], 30.0 + 1e-6)

    def test_duplicate_symbol_entry_keeps_highest_confidence_signal(self):
        rows = [
            trade("AAA", "1", confidence=0.2),
            trade("AAA", "1", confidence=0.9),
        ]
        result = simulate_long_only_portfolio(
            pd.DataFrame(rows), {"1": history("1")}, {"1": "10"},
            starting_capital=1000,
        )
        self.assertEqual(result["audit"]["eligible_rows_after_dedup"], 1)
        self.assertEqual(result["trades"][0]["signal_confidence"], 0.9)


    def test_second_signal_for_open_symbol_is_skipped(self):
        rows = [
            trade("AAA", "1", confidence=0.9, entry_date=20260102, exit_date=20260105),
            trade("AAA", "1", confidence=0.8, entry_date=20260103, exit_date=20260105),
        ]
        result = simulate_long_only_portfolio(
            pd.DataFrame(rows), {"1": history("1")}, {"1": "10"},
            starting_capital=1000,
        )
        self.assertEqual(result["summary"][0]["closed_positions"], 1)
        self.assertGreaterEqual(
            result["summary"][0]["skip_reasons"].get("symbol_already_open", 0), 1
        )

    def test_position_is_capped_by_adv_reference_and_risk_budget(self):
        row = trade(entry=100, stop=90, adv_shares=0.5)
        result = simulate_long_only_portfolio(
            pd.DataFrame([row]), {"1": history("1")}, {"1": "10"},
            starting_capital=1000,
        )
        self.assertEqual(result["summary"][0]["closed_positions"], 1)
        self.assertAlmostEqual(result["trades"][0]["shares"], 0.5, places=6)
        self.assertAlmostEqual(result["trades"][0]["notional"], 50.0, places=2)


    def test_equity_curve_rows_keep_horizon_labels_and_benchmark_alignment(self):
        short = trade()
        medium = trade()
        medium["horizon_sessions"] = 10
        benchmark = pd.DataFrame({
            "date": [20260101, 20260102, 20260103, 20260104, 20260105],
            "close": [100, 100, 105, 110, 110],
        })
        result = simulate_long_only_portfolio(
            pd.DataFrame([short, medium]),
            {"1": history("1")},
            {"1": "10"},
            {"tedpix": benchmark},
            starting_capital=1000,
        )

        curves = pd.DataFrame(result["equity_curves"])
        self.assertEqual(set(curves["horizon_sessions"]), {5, 10})
        self.assertEqual(
            curves.groupby("horizon_sessions")["date"].nunique().to_dict(),
            {5: 5, 10: 5},
        )
        self.assertEqual(
            curves.groupby("horizon_sessions")["tedpix_equity"].first().to_dict(),
            {5: 1000.0, 10: 1000.0},
        )
        self.assertEqual(
            curves.groupby("horizon_sessions")["tedpix_equity"].last().to_dict(),
            {5: 1100.0, 10: 1100.0},
        )


if __name__ == "__main__":
    unittest.main()
