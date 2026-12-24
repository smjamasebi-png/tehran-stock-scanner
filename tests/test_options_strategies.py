import math
from options.strategies import (
    evaluate_defined_risk_strategy, estimate_physical_probability_of_profit,
    passes_probability_gate, wilson_lower_bound,
)


def test_bull_call_debit_spread_has_bounded_max_loss_and_exact_breakeven():
    legs = [
        {"kind":"call","action":"buy","strike":70000,"entry_price":8000,"contracts":1,"contract_size":1000},
        {"kind":"call","action":"sell","strike":80000,"entry_price":3000,"contracts":1,"contract_size":1000},
    ]
    result = evaluate_defined_risk_strategy(legs)
    assert result["defined_risk"] is True
    assert result["max_loss_rial"] == -5_000_000
    assert result["max_profit_rial"] == 5_000_000
    assert result["breakeven_spots_rial"] == [75000.0]


def test_naked_short_call_is_rejected_as_unbounded_loss():
    legs = [{"kind":"call","action":"sell","strike":70000,"entry_price":4000,"contracts":1,"contract_size":1000}]
    result = evaluate_defined_risk_strategy(legs)
    assert result["defined_risk"] is False


def test_long_call_maximum_loss_is_premium_paid():
    legs = [{"kind":"call","action":"buy","strike":70000,"entry_price":4000,"contracts":1,"contract_size":1000}]
    result = evaluate_defined_risk_strategy(legs)
    assert result["max_loss_rial"] == -4_000_000
    assert result["max_profit_unlimited"] is True


def test_physical_probability_is_explicitly_uncalibrated():
    legs = [{"kind":"call","action":"buy","strike":70000,"entry_price":4000,"contracts":1,"contract_size":1000}]
    result = estimate_physical_probability_of_profit(legs, spot=74000, days_to_expiry=30,
        annual_drift=0.1, annual_volatility=0.4)
    assert 0 <= result["probability_profit_pct"] <= 100
    assert result["calibration_status"] == "unvalidated"


def test_wilson_gate_requires_sample_size_and_lower_bound():
    assert wilson_lower_bound(190, 200) is not None
    assert not passes_probability_gate(wins=90, observations=100)
    assert not passes_probability_gate(wins=190, observations=200, minimum_observations=300)


def test_long_call_probability_integrates_only_above_true_breakeven():
    legs = [{"kind":"call","action":"buy","strike":70000,"entry_price":4000,"contracts":1,"contract_size":1000}]
    result = estimate_physical_probability_of_profit(
        legs, spot=74000, days_to_expiry=30, annual_drift=0.1, annual_volatility=0.4
    )
    years = 30 / 365
    z = (math.log(74000 / 74000) - (0.1 - 0.5 * 0.4**2) * years) / (0.4 * math.sqrt(years))
    expected = 1 - 0.5 * (1 + math.erf(z / math.sqrt(2)))
    assert math.isclose(result["probability_profit_pct"] / 100, expected, abs_tol=0.005)
