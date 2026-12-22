import pandas as pd

from data.universe_coverage import build_marketwatch_universe_coverage


def test_marketwatch_coverage_reports_stock_counts_by_flow_without_inference():
    frame = pd.DataFrame([
        {"ins_code": "101", "flow": 1, "yVal": 300},
        {"ins_code": "102", "flow": 2, "yVal": 300},
        {"ins_code": "103", "flow": 4, "yVal": 300},
        {"ins_code": "104", "flow": 1, "yVal": 303},
    ])
    audit = build_marketwatch_universe_coverage(frame)

    assert audit["status"] == "observed_not_completeness_certified"
    assert audit["total_rows"] == 4
    assert audit["unique_ins_codes"] == 4
    assert audit["yval_300_by_flow"] == {"1": 1, "2": 1, "4": 1}
    assert audit["completeness_claim"] is False


def test_marketwatch_coverage_preserves_missing_and_duplicate_identity_metadata():
    frame = pd.DataFrame([
        {"ins_code": "101", "flow": 1, "yVal": 300},
        {"ins_code": "101", "flow": 1, "yVal": 300},
        {"ins_code": None, "flow": None, "yVal": None},
    ])
    audit = build_marketwatch_universe_coverage(frame)

    assert audit["unique_ins_codes"] == 1
    assert audit["duplicate_ins_code_rows"] == 2
    assert audit["missing_ins_code_rows"] == 1
    assert audit["missing_flow_rows"] == 1
    assert audit["missing_yval_rows"] == 1
    assert audit["flow_yval_cross_tab"][-1] == {"flow": None, "yVal": None, "rows": 1}


def test_empty_marketwatch_coverage_is_explicitly_empty():
    audit = build_marketwatch_universe_coverage(pd.DataFrame())
    assert audit["total_rows"] == 0
    assert audit["unique_ins_codes"] == 0
    assert audit["completeness_claim"] is False
