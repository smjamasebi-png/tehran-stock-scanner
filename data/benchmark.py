"""TSETMC benchmark identifiers and strict index-history normalization."""
from __future__ import annotations

import pandas as pd

# Codes are instrument identifiers (insCode), not ticker labels.
BENCHMARK_INSTRUMENTS = {
    "tedpix": "32097828799138957",
    "equal_weighted": "67130298613737946",
}


def normalize_index_history(payload: dict, expected_ins_code: str) -> pd.DataFrame:
    """Validate and normalize TSETMC Index/GetIndexB2History response.

    The index endpoint uses indexB2 and xNivInuClMresIbs for daily close.
    Reject mismatched instrument identities rather than silently accepting
    another index's observations.
    """
    if not isinstance(payload, dict):
        raise ValueError("Index history payload must be an object")
    rows = payload.get("indexB2")
    if not isinstance(rows, list) or not rows:
        return pd.DataFrame(columns=["date", "close"])
    expected = str(expected_ins_code).strip()
    normalized = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        returned = str(row.get("insCode", "")).strip()
        if returned != expected:
            raise ValueError(
                f"Index identity mismatch: requested={expected}, returned={returned or 'missing'}"
            )
        date = pd.to_numeric(pd.Series([row.get("dEven")]), errors="coerce").iloc[0]
        close = pd.to_numeric(
            pd.Series([row.get("xNivInuClMresIbs")]), errors="coerce"
        ).iloc[0]
        if pd.isna(date) or date <= 0 or pd.isna(close) or close <= 0:
            continue
        normalized.append({"date": int(date), "close": float(close)})
    frame = pd.DataFrame(normalized, columns=["date", "close"])
    if frame.empty:
        return frame
    frame = (
        frame.sort_values("date")
        .drop_duplicates("date", keep="last")
        .reset_index(drop=True)
    )
    return frame
