import pandas as pd

from execution_model import apply_liquidity_execution_audit


def _history(daily_volume=100000):
    dates = list(range(20250101, 20250122))
    volumes = [100000] * 20 + [daily_volume]
    return pd.DataFrame({"date": dates, "volume": volumes})


def _trade():
    return {
        "direction": "bullish",
        "entry_date": 20250121,
        "entry_open": 100.0,
        "staged_fills": [
            {"date": 20250121, "kind": "target_2R", "weight": 0.4, "price": 104.0},
            {"date": 20250121, "kind": "target_3R", "weight": 0.3, "price": 106.0},
            {"date": 20250121, "kind": "target_4R", "weight": 0.3, "price": 108.0},
        ],
    }


def test_normalized_liquidity_model_fills_when_volume_matches_adv():
    result = apply_liquidity_execution_audit(_trade(), _history(100000))
    assert result["liquidity_status"] == "audited"
    assert result["liquidity_fill_ratio_pct"] == 100.0
    assert result["liquidity_unfilled_weight_pct"] == 0.0
    assert result["liquidity_adjusted_gross_return_pct"] == 5.8


def test_low_volume_caps_fills_and_unfilled_shares_receive_no_credit():
    result = apply_liquidity_execution_audit(_trade(), _history(1000))
    assert result["liquidity_status"] == "audited"
    assert result["liquidity_fill_ratio_pct"] == 1.0
    assert result["liquidity_unfilled_weight_pct"] == 99.0
    assert result["liquidity_adjusted_gross_return_pct"] == 0.04


def test_liquidity_model_discloses_insufficient_adv_history():
    history = pd.DataFrame({"date": [20250101, 20250102, 20250121], "volume": [1000, 1000, 1000]})
    result = apply_liquidity_execution_audit(_trade(), history)
    assert result["liquidity_status"] == "insufficient_20d_adv"


def test_liquidity_audit_returns_each_actual_fill_for_cashflow_replay():
    result = apply_liquidity_execution_audit(_trade(), _history(1000))
    fills = result["liquidity_adjusted_staged_fills"]
    assert len(fills) == 3
    assert [row["filled_weight"] for row in fills] == [0.01, 0.0, 0.0]
    assert [row["planned_weight"] for row in fills] == [0.4, 0.3, 0.3]
    assert fills[0]["date"] == 20250121
    assert fills[0]["price"] == 104.0
    assert fills[0]["daily_capacity_shares"] == 1000.0
