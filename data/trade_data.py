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


def audit_trade_sessions(sessions, tolerance_fraction=1e-6):
    """Audit multiple dated trade-detail sessions against official daily volume.

    Each input item contains date, rows, daily_volume, and optionally error.
    A session is verified only when trade statuses/volumes are complete and
    explicitly valid deduplicated volume reconciles to the daily reference.
    """
    if sessions is None:
        sessions = []
    if not isinstance(sessions, (list, tuple)):
        raise TypeError("sessions must be a list or tuple of session dictionaries")
    if not math.isfinite(float(tolerance_fraction)) or tolerance_fraction < 0:
        raise ValueError("tolerance_fraction must be finite and non-negative")

    audits = []
    totals = Counter()
    for session in sessions:
        if not isinstance(session, dict):
            raise TypeError("each session audit input must be a dictionary")
        date = str(session.get("date", "")).strip()
        daily_volume = _number(session.get("daily_volume"))
        if session.get("error"):
            audit = {
                "date": date,
                "status": "unavailable",
                "error": str(session["error"]),
                "daily_volume": daily_volume,
            }
            audits.append(audit)
            totals["unavailable_sessions"] += 1
            continue

        _, source_audit = audit_trade_history(
            session.get("rows", []), daily_volume=daily_volume
        )
        valid_volume = float(source_audit["valid_volume_after_dedup_and_cancellation"])
        volume_matches = (
            daily_volume is not None
            and abs(valid_volume - daily_volume)
            <= max(1.0, abs(daily_volume) * float(tolerance_fraction))
        )
        # A volume match alone is insufficient when transaction IDs collide:
        # distinct payloads sharing nTran make row-level reconciliation ambiguous.
        statuses_complete = (
            source_audit["unknown_status_rows"] == 0
            and source_audit["invalid_volume_rows"] == 0
            and source_audit["ntran_collision_groups"] == 0
        )
        status = (
            "verified" if statuses_complete and volume_matches
            else "mismatch" if statuses_complete and daily_volume is not None
            else "incomplete"
        )
        audit = {
            "date": date,
            "status": status,
            "source_rows": source_audit["source_rows"],
            "valid_rows": source_audit["valid_rows"],
            "canceled_rows": source_audit["canceled_rows"],
            "unknown_status_rows": source_audit["unknown_status_rows"],
            "exact_duplicate_rows": source_audit["exact_duplicate_rows"],
            "ntran_collision_groups": source_audit["ntran_collision_groups"],
            "invalid_volume_rows": source_audit["invalid_volume_rows"],
            "valid_volume": valid_volume,
            "canceled_volume": source_audit["status_volume_sums"]["canceled"],
            "unknown_volume": source_audit["status_volume_sums"]["unknown"],
            "daily_volume": daily_volume,
            "volume_difference": (
                valid_volume - daily_volume if daily_volume is not None else None
            ),
            "valid_volume_matches_daily": bool(volume_matches),
        }
        audits.append(audit)
        totals["canceled_rows"] += source_audit["canceled_rows"]
        totals["canceled_volume"] += source_audit["status_volume_sums"]["canceled"]
        totals["unknown_rows"] += source_audit["unknown_status_rows"]
        totals["exact_duplicate_rows"] += source_audit["exact_duplicate_rows"]
        totals["ntran_collision_groups"] += source_audit["ntran_collision_groups"]
        totals["invalid_volume_rows"] += source_audit["invalid_volume_rows"]
        totals[f"{status}_sessions"] += 1

    if not audits:
        overall_status = "not_requested"
    elif totals["mismatch_sessions"]:
        overall_status = "mismatch"
    elif totals["incomplete_sessions"] or totals["unavailable_sessions"]:
        overall_status = "partial"
    elif totals["verified_sessions"] == len(audits):
        overall_status = "verified"
    else:
        overall_status = "partial"

    return {
        "status": overall_status,
        "sessions_requested": len(sessions),
        "sessions_checked": sum(1 for item in audits if item["status"] != "unavailable"),
        "verified_sessions": int(totals["verified_sessions"]),
        "mismatch_sessions": int(totals["mismatch_sessions"]),
        "incomplete_sessions": int(totals["incomplete_sessions"]),
        "unavailable_sessions": int(totals["unavailable_sessions"]),
        "canceled_rows_total": int(totals["canceled_rows"]),
        "canceled_volume_total": float(totals["canceled_volume"]),
        "unknown_rows_total": int(totals["unknown_rows"]),
        "exact_duplicate_rows_total": int(totals["exact_duplicate_rows"]),
        "ntran_collision_groups_total": int(totals["ntran_collision_groups"]),
        "invalid_volume_rows_total": int(totals["invalid_volume_rows"]),
        "sessions": audits,
        "interpretation": (
            "Historical sample only; not a full historical trade-by-trade reconciliation."
        ),
    }
