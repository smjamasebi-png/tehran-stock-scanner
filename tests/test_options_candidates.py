from options.candidates import enumerate_defined_risk_candidates


def pair(strike, call_bid, call_ask, put_bid, put_ask, code_suffix):
    return {
        "underlying":"اهرم", "underlying_code":"UA1", "underlying_last_rial":74000,
        "underlying_close_rial":73900, "underlying_spot_rial":73900,
        "underlying_traded_today":False, "strike_rial":strike, "expiry":"2026-12-30",
        "days_to_expiry":26, "contract_size_units":1000,
        "call":{"symbol":f"ضهرم{code_suffix}","ins_code":f"C{code_suffix}","bid_rial":call_bid,
                "ask_rial":call_ask,"bid_qty_contracts":10,"ask_qty_contracts":10},
        "put":{"symbol":f"طهرم{code_suffix}","ins_code":f"P{code_suffix}","bid_rial":put_bid,
               "ask_rial":put_ask,"bid_qty_contracts":10,"ask_qty_contracts":10},
    }


def test_enumerator_builds_only_defined_risk_debit_candidates():
    rows = [pair(70000, 7000, 7500, 1000, 1200, "1"),
            pair(74000, 4000, 4500, 3500, 4000, "2"),
            pair(78000, 1800, 2200, 7000, 7500, "3")]
    candidates = enumerate_defined_risk_candidates(rows)
    assert candidates
    assert all(c["probability_status"] == "unvalidated" for c in candidates)
    assert all(c["actionable_alert"] is False for c in candidates)
    assert all(c["max_loss_rial"] > 0 for c in candidates)
    assert all(c["entry_debit_rial"] > 0 for c in candidates)
    assert any(c["strategy"] == "bull_call_debit_spread" for c in candidates)
    assert any(c["strategy"] == "long_straddle" for c in candidates)


def test_missing_executable_quote_prevents_candidate():
    row = pair(74000, 0, 0, 3500, 4000, "2")
    row["call"]["ask_rial"] = None
    assert not [c for c in enumerate_defined_risk_candidates([row]) if c["strategy"] == "long_call"]


def test_crossed_option_market_is_rejected():
    row = pair(74000, 4500, 4300, 3500, 4000, "2")
    candidates = enumerate_defined_risk_candidates([row])
    assert not [c for c in candidates if c["strategy"] in {"long_call", "bull_call_debit_spread"}]
    assert all(leg["kind"] != "call" for c in candidates for leg in c["legs"])
