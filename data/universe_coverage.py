"""Auditable market-watch coverage counts without assuming flow semantics."""
from __future__ import annotations

import pandas as pd


def build_marketwatch_universe_coverage(instruments: pd.DataFrame) -> dict:
    """Summarize raw MarketWatch coverage by flow and instrument type.

    This is an observation report, not proof that an exchange universe is
    complete. It preserves unknown/missing metadata and never infers a market
    from ticker suffixes or display names.
    """
    frame = instruments.copy() if isinstance(instruments, pd.DataFrame) else pd.DataFrame()
    total_rows = int(len(frame))
    if "ins_code" not in frame.columns:
        frame["ins_code"] = pd.NA
    if "flow" not in frame.columns:
        frame["flow"] = pd.NA
    if "yVal" not in frame.columns:
        frame["yVal"] = pd.NA

    codes = frame["ins_code"].astype("string").str.strip()
    valid_codes = codes.notna() & codes.ne("") & codes.str.lower().ne("nan")
    duplicate_mask = valid_codes & codes.duplicated(keep=False)
    flow = pd.to_numeric(frame["flow"], errors="coerce")
    yval = pd.to_numeric(frame["yVal"], errors="coerce")

    flow_counts = (
        flow.fillna(-1).astype(int).value_counts().sort_index().to_dict()
    )
    yval_counts = (
        yval.fillna(-1).astype(int).value_counts().sort_index().to_dict()
    )
    cross = pd.DataFrame({"flow": flow, "yVal": yval})
    cross["flow"] = cross["flow"].map(lambda value: int(value) if pd.notna(value) else None)
    cross["yVal"] = cross["yVal"].map(lambda value: int(value) if pd.notna(value) else None)
    grouped = (
        cross.groupby(["flow", "yVal"], dropna=False)
        .size().reset_index(name="rows")
        .sort_values(["flow", "yVal"], na_position="last")
    )
    cross_rows = [
        {
            "flow": int(row.flow) if pd.notna(row.flow) else None,
            "yVal": int(row.yVal) if pd.notna(row.yVal) else None,
            "rows": int(row.rows),
        }
        for row in grouped.itertuples(index=False)
    ]
    stock_by_flow = {}
    for market_flow, count in flow[yval.eq(300)].value_counts(dropna=False).items():
        key = str(int(market_flow)) if pd.notna(market_flow) else "missing"
        stock_by_flow[key] = int(count)

    return {
        "status": "observed_not_completeness_certified",
        "total_rows": total_rows,
        "unique_ins_codes": int(codes[valid_codes].nunique()),
        "missing_ins_code_rows": int((~valid_codes).sum()),
        "duplicate_ins_code_rows": int(duplicate_mask.sum()),
        "missing_flow_rows": int(flow.isna().sum()),
        "missing_yval_rows": int(yval.isna().sum()),
        "flow_counts": {str(key): int(value) for key, value in flow_counts.items()},
        "yval_counts": {str(key): int(value) for key, value in yval_counts.items()},
        "yval_300_by_flow": stock_by_flow,
        "flow_yval_cross_tab": cross_rows,
        "identity_policy": "ins_code_exact; no ticker-only matching",
        "completeness_claim": False,
    }
