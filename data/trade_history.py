"""Safe normalization and reconciliation for TSETMC trade-detail rows.

Only byte-for-byte-equivalent logical rows are deduplicated. Repeated nTran
values with different fields (for example, different hEven timestamps) remain
separate trades. Rows marked canceled are excluded from valid volume; unknown
status rows are retained separately and prevent a complete reconciliation.
"""
import json
import math

import pandas as pd


def classify_canceled(value):
    if isinstance(value, bool):
        return "canceled" if value else "valid"
    if value is None:
        return "unknown"
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return "unknown"
        if float(value) == 0:
            return "valid"
        if float(value) == 1:
            return "canceled"
        return "unknown"
    normalized = str(value).strip().lower()
    if normalized in {"false", "0", "no", "n", "valid"}:
        return "valid"
    if normalized in {"true", "1", "yes", "y", "canceled", "cancelled"}:
        return "canceled"
    return "unknown"


def _number(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _signature(row):
    return json.dumps(
        row, sort_keys=True, ensure_ascii=False,
        separators=(",", ":"), default=str
    )


def reconcile_trade_history(rows, daily_volume=None, tolerance=1.0):
    """Deduplicate exact copies and separate valid/canceled/unknown trades."""
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        raise TypeError("trade history must be a list of row objects")

    unique_rows = []
    seen = set()
    duplicate_rows = 0
    duplicate_volume = 0.0

    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("each trade-history row must be an object")
        signature = _signature(row)
        if signature in seen:
            duplicate_rows += 1
            volume = _number(row.get("qTitTran"))
            if volume is not None:
                duplicate_volume += volume
            continue
        seen.add(signature)
        unique_rows.append(row)

    groups = {"valid": [], "canceled": [], "unknown": []}
    volumes = {"valid": 0.0, "canceled": 0.0, "unknown": 0.0}
    missing_volume_rows = 0

    for row in unique_rows:
        status = classify_canceled(row.get("canceled"))
        groups[status].append(row)
        volume = _number(row.get("qTitTran"))
        if volume is None:
            missing_volume_rows += 1
        else:
            volumes[status] += volume

    daily = _number(daily_volume)
    status_complete = not groups["unknown"] and missing_volume_rows == 0
    matches_daily = (
        status_complete and daily is not None
        and math.isclose(volumes["valid"], daily, rel_tol=1e-6, abs_tol=tolerance)
    )

    return {
        "raw_row_count": len(rows),
        "unique_row_count": len(unique_rows),
        "exact_duplicate_rows": duplicate_rows,
        "exact_duplicate_volume": duplicate_volume,
        "valid_rows": groups["valid"],
        "canceled_rows": groups["canceled"],
        "unknown_rows": groups["unknown"],
        "status_row_counts": {key: len(value) for key, value in groups.items()},
        "status_volume_sums": volumes,
        "valid_volume": volumes["valid"],
        "canceled_volume": volumes["canceled"],
        "unknown_volume": volumes["unknown"],
        "missing_volume_rows": missing_volume_rows,
        "status_complete": status_complete,
        "daily_volume": daily,
        "valid_volume_minus_daily": (
            volumes["valid"] - daily if daily is not None else None
        ),
        "valid_volume_matches_daily": matches_daily,
        "clean_rows": groups["valid"],
    }


def prepare_valid_trade_history(rows):
    """Return only deduplicated, explicitly valid trade rows as a DataFrame.

    Canceled and unknown rows are never silently promoted to valid trades.
    Call reconcile_trade_history first when an audit trail is also required.
    """
    audit = reconcile_trade_history(rows)
    return pd.DataFrame(audit["clean_rows"])
