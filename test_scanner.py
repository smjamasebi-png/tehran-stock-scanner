import json
import tempfile
from pathlib import Path
import pandas as pd
import scanner

from scanner import build_trade_plan, prepare_valid_history, _write_reports, count_instrument_universes


def test_prepare_valid_history_deduplicates_and_excludes_bad_rows():
    raw = pd.DataFrame([
        {"date": 20260101, "close": 100, "last": 100, "high": 105, "low": 95, "volume": 1000},
        {"date": 20260102, "close": 102, "last": 102, "high": 106, "low": 98, "volume": 1200},
        # Duplicate date: existing keep-last reconciliation must retain this row.
        {"date": 20260102, "close": 103, "last": 103, "high": 107, "low": 99, "volume": 1300},
        {"date": 20260103, "close": 110, "last": 110, "high": 108, "low": 100, "volume": 1400},
        {"date": 20260104, "close": 104, "last": 104, "high": 108, "low": 100, "volume": 0},
    ])
    cleaned, audit = prepare_valid_history(raw)
    assert cleaned["date"].tolist() == [20260101, 20260102]
    assert cleaned.iloc[-1]["close"] == 103
    assert audit["duplicate_dates"] == 1
    assert audit["usable_records"] == 2
    assert audit["excluded_records_after_validation"] == 2


def test_empty_history_returns_empty_result():
    cleaned, audit = prepare_valid_history(pd.DataFrame())
    assert cleaned.empty
    assert audit["records"] == 0


def test_trade_plan_uses_previous_twenty_sessions_and_calculates_r_targets():
    rows = []
    for index in range(21):
        rows.append({
            "close": 100 + index,
            "high": 105 + index,
            "low": 95 + index,
            "ATR_14": 2.0,
        })
    # Latest session has an extreme range; it must not contaminate prior-20 S/R.
    rows[-1].update({"close": 120.0, "high": 999.0, "low": 1.0, "ATR_14": 2.0})
    plan = build_trade_plan(pd.DataFrame(rows))

    assert plan is not None
    assert plan["entry_reference"] == 120.0
    assert plan["support_20"] == 95.0
    assert plan["resistance_20"] == 124.0
    assert plan["stop_loss_reference"] == 94.0
    assert plan["risk_per_share"] == 26.0
    assert plan["target_1_2R"] == 172.0
    assert plan["target_2_3R"] == 198.0


def test_trade_plan_requires_sufficient_history_and_atr():
    assert build_trade_plan(pd.DataFrame([{"close": 100, "ATR_14": 2}])) is None
    rows = pd.DataFrame([
        {"close": 100, "high": 102, "low": 98, "ATR_14": 0}
        for _ in range(21)
    ])
    assert build_trade_plan(rows) is None


def test_write_reports_preserves_structured_json_candidates():
    with tempfile.TemporaryDirectory() as temp_dir:
        original_report_dir = scanner.REPORT_DIR
        scanner.REPORT_DIR = Path(temp_dir)
        try:
            plan = {"entry_reference": 100.0, "stop_loss_reference": 95.0}
            frame = pd.DataFrame([
                {
                    "symbol": "TEST", "ins_code": "123", "score": 88.0,
                    "rating": "strong", "date": 20261130, "close": 100.0,
                    "points": 88, "available_points": 100,
                    "reasons": ["روند صعودی"], "error": None,
                    "trade_plan": plan,
                },
                {
                    "symbol": "OLD", "ins_code": "456", "score": None,
                    "rating": "insufficient_history", "date": None, "close": None,
                    "points": None, "available_points": None,
                    "reasons": [], "error": "Only 20 usable daily records.",
                    "trade_plan": None,
                },
            ])
            scored = frame[frame["score"].notna()].copy()
            _write_reports(frame, scored, universe_counts={"common_stocks": 2})
            summary = json.loads((Path(temp_dir) / "scan_summary.json").read_text(encoding="utf-8"))
            candidate = summary["candidates"][0]
            assert candidate["reasons"] == ["روند صعودی"]
            assert candidate["trade_plan"] == plan
            assert summary["insufficient_history"] == 1
            assert summary["errors"] == 0
        finally:
            scanner.REPORT_DIR = original_report_dir


def test_tsetmc_asset_type_codes_keep_facility_rights_separate_from_funds():
    instruments = pd.DataFrame({"yVal": [300, 300, 301, 302, 303, 303, 310]})
    counts = count_instrument_universes(instruments)
    assert counts == {
        "common_stocks": 2,
        "rights": 1,
        "facility_rights": 1,
        "fund_units": 2,
        "other_instruments": 1,
    }


if __name__ == "__main__":
    test_prepare_valid_history_deduplicates_and_excludes_bad_rows()
    test_empty_history_returns_empty_result()
    test_trade_plan_uses_previous_twenty_sessions_and_calculates_r_targets()
    test_trade_plan_requires_sufficient_history_and_atr()
    test_write_reports_preserves_structured_json_candidates()
    test_tsetmc_asset_type_codes_keep_facility_rights_separate_from_funds()
    print("All scanner pipeline tests passed.")
