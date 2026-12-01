import pandas as pd

from data.candidate_lists import build_candidate_lists


def row(symbol, score, rating="strong", coverage=100, volume="verified", plan=True):
    return {
        "symbol": symbol,
        "ins_code": symbol + "-id",
        "score": score,
        "rating": rating,
        "available_points": coverage,
        "volume_audit_status": volume,
        "history_quality_status": "verified",
        "history_records": 250,
        "close": 100,
        "family_scores": {
            "trend": {"score": 80}, "momentum": {"score": 70},
            "participation": {"score": 60}, "trend_strength": {"score": 90},
        },
        "fundamental_analysis": {"status": "awaiting_verified_codal_statements", "score": None},
        "reasons": ["روند صعودی", "شتاب مثبت"],
        "trade_plan": ({
            "entry_reference": 100,
            "support_20": 95,
            "resistance_20": 110,
            "stop_loss_reference": 90,
            "target_1_2R": 120,
            "target_2_3R": 130,
        } if plan else None),
    }


def test_three_lists_are_separate_ranked_and_capped(tmp_path):
    rows = [row(f"S{i}", 90 - i) for i in range(14)]
    rows += [row(f"W{i}", 70 - i, rating="watch") for i in range(7)]
    rows += [row("PENDING", 88, volume="unverified")]
    result = build_candidate_lists(pd.DataFrame(rows), tmp_path)

    assert result["counts"] == {
        "top_20_stocks": 20,
        "ready_for_entry_review_10": 10,
        "watchlist_5": 5,
        "no_entry_10": 0,
    }
    assert result["lists"]["ready_for_entry_review_10"][0]["symbol"] == "S0"
    assert [x["rank"] for x in result["lists"]["top_20_stocks"]] == list(range(1, 21))
    assert [x["rank"] for x in result["lists"]["ready_for_entry_review_10"]] == list(range(1, 11))
    assert result["lists"]["top_20_stocks"][0]["family_scores"]["trend"] == 80
    assert result["lists"]["top_20_stocks"][0]["fundamental_score"] is None
    top_csv = pd.read_csv(tmp_path / "top_20_stocks.csv")
    assert {"rank", "composite_score", "technical_score", "coverage_pct", "trend_score",
            "momentum_score", "participation_score", "trend_strength_score",
            "fundamental_score", "fundamental_status", "reason_summary"}.issubset(top_csv.columns)
    assert top_csv["rank"].tolist() == list(range(1, 21))
    assert all(x["volume_audit_status"] == "verified"
               for x in result["lists"]["ready_for_entry_review_10"])
    assert "pullback_entry_low" in top_csv.columns
    assert "breakout_trigger" in top_csv.columns
    assert "pullback_reward_risk_target_1" in top_csv.columns
    assert "breakout_reward_risk_target_2" in top_csv.columns
    assert "history_years_available" in top_csv.columns
    assert "history_5y_score" in top_csv.columns
    assert "corporate_actions_status" in top_csv.columns
    assert "corporate_action_feed_status" in top_csv.columns
    ready_codes = {x["ins_code"] for x in result["lists"]["ready_for_entry_review_10"]}
    watch_codes = {x["ins_code"] for x in result["lists"]["watchlist_5"]}
    assert ready_codes.isdisjoint(watch_codes)
    assert (tmp_path / "top_20_stocks.csv").exists()
    assert (tmp_path / "ready_for_entry_review_10.csv").exists()
    assert (tmp_path / "watchlist_5.csv").exists()
    assert (tmp_path / "no_entry_10.csv").exists()


def test_strong_but_unverified_is_watch_not_ready(tmp_path):
    frame = pd.DataFrame([row("A", 90, volume="unverified")])
    result = build_candidate_lists(frame, tmp_path)
    assert result["counts"]["ready_for_entry_review_10"] == 0
    assert result["lists"]["watchlist_5"][0]["symbol"] == "A"


def test_invalid_trade_levels_prevent_ready_classification(tmp_path):
    item = row("A", 90)
    item["trade_plan"]["stop_loss_reference"] = 105
    result = build_candidate_lists(pd.DataFrame([item]), tmp_path)
    assert result["counts"]["ready_for_entry_review_10"] == 0
    assert result["counts"]["watchlist_5"] == 1


def test_overhead_or_equal_resistance_prevents_ready_classification(tmp_path):
    item = row("A", 90)
    item["trade_plan"]["resistance_20"] = 100
    result = build_candidate_lists(pd.DataFrame([item]), tmp_path)
    assert result["counts"]["ready_for_entry_review_10"] == 0
    assert result["counts"]["watchlist_5"] == 1


def test_unverified_history_quality_prevents_ready_classification(tmp_path):
    item = row("A", 90)
    item["history_quality_status"] = "insufficient"
    result = build_candidate_lists(pd.DataFrame([item]), tmp_path)
    assert result["counts"]["ready_for_entry_review_10"] == 0
    assert result["counts"]["watchlist_5"] == 1


def test_lists_rank_by_composite_score_when_available(tmp_path):
    a = row("TECH_HIGH", 95)
    a["composite_score"] = 65
    a["composite_coverage_pct"] = 80
    b = row("COMPOSITE_HIGH", 75)
    b["composite_score"] = 88
    b["composite_coverage_pct"] = 80
    result = build_candidate_lists(pd.DataFrame([a, b]), tmp_path)
    assert result["lists"]["top_20_stocks"][0]["symbol"] == "COMPOSITE_HIGH"
    assert result["lists"]["top_20_stocks"][0]["composite_score"] == 88
    ready_symbols = {x["symbol"] for x in result["lists"]["ready_for_entry_review_10"]}
    watch_symbols = {x["symbol"] for x in result["lists"]["watchlist_5"]}
    assert "COMPOSITE_HIGH" in ready_symbols
    assert "TECH_HIGH" in watch_symbols
