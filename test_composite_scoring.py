from data.composite_scoring import calculate_composite_score, WEIGHTS

def test_missing_fundamentals_are_excluded_and_coverage_is_reported():
    item={"score":80,"fundamental_analysis":{"status":"awaiting_verified_codal_statements","score":None},
          "history_quality_status":"verified","volume_audit_status":"unverified","block_trade_status":"not_assessed",
          "price_patterns":{"elliott":[],"classical":[]},
          "price_action":{"market_structure":{"trend":"bullish"},"setups":[]},
          "divergences":{"signals":[]},"fibonacci":{"status":"analyzed","direction":"bullish","confluence":[]},
          "advanced_analysis":{"multi_timeframe":{"weekly":{"status":"ok","trend":"bullish"},"monthly":{"status":"ok","trend":"mixed"}},
            "relative_strength":{"benchmarks":{"tedpix":{"windows":{"20":{"excess_return_pct":2}}}}},
            "risk":{"status":"ok","annualized_volatility_pct":30,"max_drawdown_60d_pct":-12}},
          "family_scores":{"participation":{"score":70}},"money_flow":{"status":"unavailable"}}
    r=calculate_composite_score(item)
    assert 0<=r["composite_score"]<=100
    assert r["composite_coverage_pct"]==80.0
    assert r["composite_components"]["fundamentals"]["score"] is None
    assert r["data_integrity"]["block_trades"]=="not_assessed"
    assert r["data_integrity"]["corporate_actions_adjustment"]=="not_verified"

def test_fundamental_score_requires_verified_status():
    r=calculate_composite_score({"score":60,"fundamental_analysis":{"status":"scored","score":90}})
    assert r["composite_components"]["fundamentals"]["score"]==90
    assert r["composite_coverage_pct"]==60.0

def test_weights_sum_to_100():
    assert sum(WEIGHTS.values())==100
