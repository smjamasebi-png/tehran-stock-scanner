import pandas as pd

from data.portfolio_backtest import simulate_long_only_portfolio


def test_equity_curve_rows_keep_their_horizon_and_benchmark_alignment():
    trades = pd.DataFrame([
        {
            "instrument_type": "stock",
            "direction": "bullish",
            "entry_date": 20250101,
            "exit_date": 20250102,
            "entry_open": 100.0,
            "staged_exit_date": 20250102,
            "staged_exit_status": "completed",
            "staged_stop_price": 90.0,
            "liquidity_adjusted_gross_return_pct": 5.0,
            "round_trip_cost_bps": 0.0,
            "liquidity_status": "audited",
            "liquidity_reference_position_shares": 10000.0,
            "symbol": "TEST",
            "ins_code": "TEST-ID",
            "horizon_sessions": horizon,
        }
        for horizon in (5, 10)
    ])
    history = {
        "TEST-ID": pd.DataFrame([
            {"date": 20250101, "close": 100.0},
            {"date": 20250102, "close": 105.0},
        ])
    }
    benchmark = {
        "tedpix": pd.DataFrame([
            {"date": 20250101, "close": 1000.0},
            {"date": 20250102, "close": 1100.0},
        ])
    }

    result = simulate_long_only_portfolio(
        trades,
        history,
        benchmark_history=benchmark,
        starting_capital=1_000_000.0,
    )

    assert result["status"] == "completed"
    curves = pd.DataFrame(result["equity_curves"])
    assert set(curves["horizon_sessions"]) == {5, 10}
    assert curves.groupby("horizon_sessions")["date"].nunique().to_dict() == {5: 2, 10: 2}
    assert curves.groupby("horizon_sessions")["tedpix_equity"].first().to_dict() == {
        5: 1_000_000.0,
        10: 1_000_000.0,
    }
    assert curves.groupby("horizon_sessions")["tedpix_equity"].last().to_dict() == {
        5: 1_100_000.0,
        10: 1_100_000.0,
    }
