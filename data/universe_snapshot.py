"""Build timezone-correct, auditable point-in-time market-universe snapshots."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

AFTER_CLOSE_CRON = "15 9 * * 0-3,6"


def _capture_type(event_name: str | None, schedule: str | None) -> str:
    event = str(event_name or "").strip().lower()
    if event == "schedule" and str(schedule or "").strip() == AFTER_CLOSE_CRON:
        return "scheduled_after_close"
    if event == "workflow_dispatch":
        return "manual_dispatch"
    if event == "push":
        return "push_triggered"
    return event or "unknown"


def build_universe_snapshot(
    regular: pd.DataFrame,
    special: pd.DataFrame,
    *,
    run_id: str | int,
    event_name: str | None = None,
    schedule: str | None = None,
    captured_at_utc: datetime | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Combine regular and special yVal=300 rows with Tehran-local snapshot metadata."""
    regular_frame = regular.copy() if isinstance(regular, pd.DataFrame) else pd.DataFrame()
    special_frame = special.copy() if isinstance(special, pd.DataFrame) else pd.DataFrame()
    regular_count = int(len(regular_frame))
    special_count = int(len(special_frame))

    regular_frame["universe_class"] = "regular_common_stock"
    if "special_market_classification" in special_frame.columns:
        special_frame["universe_class"] = special_frame["special_market_classification"].fillna(
            "special_market_variant"
        )
    else:
        special_frame["universe_class"] = "special_market_variant"

    frame = pd.concat([regular_frame, special_frame], ignore_index=True, sort=False)
    if "ins_code" not in frame.columns:
        raise ValueError("universe snapshot requires ins_code")
    frame["ins_code"] = frame["ins_code"].astype("string").str.strip()
    input_rows = int(len(frame))
    frame = frame[
        frame["ins_code"].notna()
        & frame["ins_code"].ne("")
        & frame["ins_code"].str.lower().ne("nan")
    ].copy()
    invalid_ins_code_rows_removed = input_rows - len(frame)
    valid_rows_before_deduplication = int(len(frame))
    frame = frame.drop_duplicates("ins_code", keep="first").reset_index(drop=True)
    duplicate_codes_removed = valid_rows_before_deduplication - len(frame)

    captured = captured_at_utc or datetime.now(timezone.utc)
    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=timezone.utc)
    captured = captured.astimezone(timezone.utc)
    tehran_now = captured.astimezone(ZoneInfo("Asia/Tehran"))
    capture_type = _capture_type(event_name, schedule)

    frame["snapshot_run_id"] = str(run_id)
    frame["snapshot_created_at_utc"] = captured.isoformat()
    frame["snapshot_session_date_tehran"] = tehran_now.strftime("%Y%m%d")
    frame["snapshot_year_tehran"] = tehran_now.strftime("%Y")
    frame["snapshot_capture_type"] = capture_type

    audit = {
        "status": "available" if not frame.empty else "empty",
        "snapshot_run_id": str(run_id),
        "snapshot_created_at_utc": captured.isoformat(),
        "snapshot_session_date_tehran": tehran_now.strftime("%Y%m%d"),
        "snapshot_year_tehran": tehran_now.strftime("%Y"),
        "snapshot_capture_type": capture_type,
        "regular_input_rows": regular_count,
        "special_input_rows": special_count,
        "unique_instrument_codes": int(frame["ins_code"].nunique()),
        "invalid_ins_code_rows_removed": int(invalid_ins_code_rows_removed),
        "duplicate_codes_removed": int(duplicate_codes_removed),
        "identity_key": "exact_ins_code",
        "duplicate_precedence": "regular_common_stock_before_special_variant",
    }
    return frame, audit
