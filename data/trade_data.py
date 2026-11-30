"""Conservative normalization and audit helpers for TSETMC trade-history rows.

The source payload is never mutated. Only exact, full-row duplicates are
excluded from calculated totals. Repeated nTran values with different payloads
are retained and reported as collisions for manual/source-level investigation.
Call this module for one instrument code at a time; block instruments must be
audited separately and must never be silently merged into regular-symbol data.
"""

import json
import math
from collections import Counter, defaultdict


def _number(value):
    """Return a finite float for numeric values, otherwise None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def classify_canceled(value):
    """Classify TSETMC canceled flag as valid, canceled, or unknown."""
    if isinstance(value, bool):
        return "canceled" if value else "valid"
    if value is None:
        return "unknown"

    text = str(value).strip().lower()
    if text in {"0", "0.0", "false", "no", "valid"}:
        return "valid"
    if text in {"1", "1.0", "true", "yes", "canceled", "cancelled"}:
        return "canceled"

    numeric = _number(value)
    if numeric == 0:
        return "valid"
    if numeric == 1:
        return "canceled"
    return "unknown"


def _signature(row):
    """Stable signature of every source field, preserving missing vs null."""
    return json.dumps(
        row,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


def audit_trade_history(rows, daily_volume=None, daily_count=None):
    """Return enriched rows and a conservative reconciliation summary.

    Exact full-row duplicates are marked and excluded after their first
    occurrence. Canceled and unknown-status rows remain visible but are not
    included in valid volume. Rows sharing nTran but differing in any source
    field are retained and counted as nTran collisions.
    """
    if rows is None:
        rows = []
    if not isinstance(rows, (list, tuple)):
        raise TypeError("rows must be a list or tuple of trade dictionaries")

    seen_signatures = set()
    ntran_signatures = defaultdict(set)
    enriched = []
    status_counts = Counter()
    status_volumes = Counter()
    raw_volume = 0.0
    invalid_volume_rows = 0
    duplicate_rows = 0
    valid_unique_ntran = set()
    valid_rows_without_ntran = 0

    for index, source_row in enumerate(rows):
        if not isinstance(source_row, dict):
            raise TypeError(f"trade row {index} is not a dictionary")

        row = dict(source_row)
        status = classify_canceled(row.get("canceled"))
        signature = _signature(source_row)
        duplicate = signature in seen_signatures
        seen_signatures.add(signature)

        volume = _number(row.get("qTitTran"))
        if volume is None or volume < 0:
            invalid_volume_rows += 1
            volume = 0.0
        else:
            raw_volume += volume
            status_volumes[status] += volume

        ntran_number = _number(row.get("nTran"))
        ntran = int(ntran_number) if ntran_number is not None and ntran_number.is_integer() else None
        if ntran is not None:
            ntran_signatures[ntran].add(signature)

        if duplicate:
            duplicate_rows += 1

        counted = not duplicate and status == "valid"
        if counted and ntran is not None:
            valid_unique_ntran.add(ntran)
        elif counted:
            valid_rows_without_ntran += 1

        row.update({
            "_trade_status": status,
            "_is_exact_duplicate": duplicate,
            "_counted_as_valid": counted,
            "_counted_volume": volume if counted else 0.0,
        })
        enriched.append(row)
        status_counts[status] += 1

    collision_groups = {
        ntran: signatures
        for ntran, signatures in ntran_signatures.items()
        if len(signatures) > 1
    }

    valid_volume = sum(row["_counted_volume"] for row in enriched)
    unique_valid_count = len(valid_unique_ntran) + valid_rows_without_ntran

    expected_volume = _number(daily_volume)
    expected_count = _number(daily_count)

    summary = {
        "source_rows": len(rows),
        "valid_rows": status_counts["valid"],
        "canceled_rows": status_counts["canceled"],
        "unknown_status_rows": status_counts["unknown"],
        "exact_duplicate_rows": duplicate_rows,
        "ntran_collision_groups": len(collision_groups),
        "invalid_volume_rows": invalid_volume_rows,
        "raw_volume_all_statuses": raw_volume,
        "valid_volume_after_dedup_and_cancellation": valid_volume,
        "valid_unique_trade_count": unique_valid_count,
        "valid_rows_without_ntran": valid_rows_without_ntran,
        "status_volume_sums": {
            "valid": status_volumes["valid"],
            "canceled": status_volumes["canceled"],
            "unknown": status_volumes["unknown"],
        },
        # A repeated nTran with differing payloads is retained for volume,
        # but its meaning is ambiguous; do not claim reconciliation is complete.
        "volume_complete": (
            status_counts["unknown"] == 0
            and invalid_volume_rows == 0
            and len(collision_groups) == 0
        ),
        "trade_count_complete": (
            status_counts["unknown"] == 0
            and len(collision_groups) == 0
        ),
        "daily_volume_reference": expected_volume,
        "daily_volume_difference": (
            valid_volume - expected_volume if expected_volume is not None else None
        ),
        "daily_count_reference": expected_count,
        "daily_count_difference": (
            unique_valid_count - expected_count if expected_count is not None else None
        ),
        "ntran_collision_values": sorted(collision_groups),
    }

    return enriched, summary
