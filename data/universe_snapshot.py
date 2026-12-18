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


_NULL_LIKE_IDENTIFIERS = {"nan", "none", "null", "<na>", "nat"}


def _normalized_values(series: pd.Series) -> list[str]:
    """Return stable non-empty text identities without fuzzy ticker matching."""
    values = {
        str(value).strip()
        for value in series.dropna().tolist()
        if str(value).strip()
        and str(value).strip().lower() not in _NULL_LIKE_IDENTIFIERS
    }
    return sorted(values)


def build_universe_snapshot(
    regular: pd.DataFrame,
    special: pd.DataFrame,
    *,
    run_id: str | int,
    event_name: str | None = None,
    schedule: str | None = None,
    captured_at_utc: datetime | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Combine regular and special yVal=300 rows with Tehran-local snapshot metadata.

    Exact insCode remains the instrument identity. It is not a company identity:
    company counts are reported only when a recognized company-identifier field is
    explicitly present and duplicate identities do not conflict; ticker counts
    are labeled separately.
    """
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

    # Do not silently hide conflicting metadata when the same instrument code
    # occurs in both input universes. Regular rows retain precedence, but every
    # disagreement is surfaced in the audit for manual reconciliation.
    identity_columns = [
        column for column in (
            "symbol", "name", "company_id", "company_code", "company_isin",
            "special_market_classification", "universe_class",
        )
        if column in frame.columns
    ]
    duplicate_identity_disagreements = []
    duplicate_rows = frame[frame.duplicated("ins_code", keep=False)]
    for ins_code, group in duplicate_rows.groupby("ins_code", sort=True):
        differing_fields = {
            column: _normalized_values(group[column])
            for column in identity_columns
            if len(_normalized_values(group[column])) > 1
        }
        if differing_fields:
            duplicate_identity_disagreements.append({
                "ins_code": str(ins_code),
                "row_count": int(len(group)),
                "differing_fields": differing_fields,
            })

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

    # These are deliberately separate metrics. A ticker is not a verified
    # legal/company identity, and insCode is an instrument identifier.
    symbol_count = None
    if "symbol" in frame.columns:
        symbol_count = len(_normalized_values(frame["symbol"]))
    company_identity_fields = ("company_id", "company_code", "company_isin")
    available_company_fields = [
        column for column in company_identity_fields if column in frame.columns
    ]

    def _identifier_mask(column: str) -> pd.Series:
        values = frame[column].astype("string").str.strip()
        return (
            values.notna()
            & values.ne("")
            & values.str.lower().ne("nan")
            & ~values.str.lower().isin({"nan", "none", "null", "<na>", "nat"})
        )

    # Prefer a complete identifier column. If none is complete, retain the
    # best available field for diagnostics but never present its partial
    # unique-value count as the total number of companies.
    company_id_column = next(
        (column for column in available_company_fields
         if len(frame) and bool(_identifier_mask(column).all())),
        next(
            (column for column in available_company_fields
             if bool(_identifier_mask(column).any())),
            None,
        ),
    )
    company_id_coverage_count = (
        int(_identifier_mask(company_id_column).sum())
        if company_id_column else 0
    )
    company_id_coverage_pct = (
        round(100.0 * company_id_coverage_count / len(frame), 2)
        if len(frame) else 0.0
    )
    company_identity_conflict = any(
        set(company_identity_fields).intersection(item["differing_fields"])
        for item in duplicate_identity_disagreements
    )
    company_identity_complete = (
        bool(company_id_column)
        and company_id_coverage_count == len(frame)
        and len(frame) > 0
    )
    distinct_company_count = (
        len(_normalized_values(frame[company_id_column]))
        if company_identity_complete and not company_identity_conflict else None
    )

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
        "unique_ticker_symbols": symbol_count,
        "distinct_company_count": distinct_company_count,
        "company_identity_status": (
            "identity_conflict"
            if company_identity_conflict
            else "recognized_identifier_available"
            if company_identity_complete
            else "partial_identifier_coverage"
            if company_id_column
            else "unavailable_no_recognized_company_identifier"
        ),
        "company_identity_column": company_id_column,
        "company_identity_rows_with_id": company_id_coverage_count,
        "company_identity_coverage_pct": company_id_coverage_pct,
        "invalid_ins_code_rows_removed": int(invalid_ins_code_rows_removed),
        "duplicate_codes_removed": int(duplicate_codes_removed),
        "duplicate_identity_disagreement_groups": int(len(duplicate_identity_disagreements)),
        "duplicate_identity_disagreements_sample": duplicate_identity_disagreements[:25],
        "identity_key": "exact_ins_code",
        "duplicate_precedence": "regular_common_stock_before_special_variant",
        "identity_metric_note": (
            "insCode counts instruments; ticker symbols are not guaranteed to be "
            "one-to-one with companies. Company count is null unless a recognized company "
            "identifier is supplied for every instrument without conflicting duplicate identities."
        ),
    }
    return frame, audit



def audit_universe_history_archive(
    snapshot_dir: str,
    *,
    minimum_unique_dates: int = 60,
    minimum_span_days: int = 90,
) -> dict:
    """Audit whether archived after-close snapshots are sufficient for PIT research.

    This is an archive-readiness gate only; it does not itself reconstruct a
    point-in-time backtest. Every file must contain one scheduled after-close
    capture date, one run ID, and unique exact instrument codes.
    """
    from pathlib import Path

    root = Path(snapshot_dir)
    files = sorted(root.glob("market-universe-*.csv")) if root.is_dir() else []
    required = {
        "ins_code", "snapshot_run_id", "snapshot_created_at_utc",
        "snapshot_session_date_tehran", "snapshot_capture_type",
    }
    file_audits = []
    dates = set()
    all_codes = set()
    invalid_files = []
    for path in files:
        try:
            frame = pd.read_csv(path, dtype="string")
        except Exception as exc:
            invalid_files.append(path.name)
            file_audits.append({
                "file": path.name, "status": "unreadable",
                "error": f"{type(exc).__name__}: {exc}",
            })
            continue
        missing = sorted(required - set(frame.columns))
        if missing or frame.empty:
            invalid_files.append(path.name)
            file_audits.append({
                "file": path.name, "status": "invalid_schema_or_empty",
                "missing_columns": missing, "rows": int(len(frame)),
            })
            continue
        capture_types = set(frame["snapshot_capture_type"].dropna().astype(str))
        session_dates = set(frame["snapshot_session_date_tehran"].dropna().astype(str))
        run_ids = set(frame["snapshot_run_id"].dropna().astype(str))
        codes = frame["ins_code"].astype("string").str.strip()
        invalid_codes = int((codes.isna() | ~codes.str.fullmatch(r"\d+").fillna(False)).sum())
        duplicate_codes = int(codes.duplicated(keep=False).sum())
        metadata_columns = (
            "snapshot_run_id", "snapshot_created_at_utc",
            "snapshot_session_date_tehran", "snapshot_capture_type",
        )
        metadata_complete = all(
            frame[column].notna().all()
            and frame[column].astype("string").str.strip().ne("").all()
            for column in metadata_columns
        )
        created_at = pd.to_datetime(
            frame["snapshot_created_at_utc"], utc=True, errors="coerce"
        )
        timestamp_valid = bool(created_at.notna().all())
        timestamp_session_match = False
        if timestamp_valid:
            tehran_dates = created_at.dt.tz_convert("Asia/Tehran").dt.strftime("%Y%m%d")
            timestamp_session_match = bool(
                tehran_dates.astype(str).eq(
                    frame["snapshot_session_date_tehran"].astype(str)
                ).all()
            )
        filename_run_id = path.stem.removeprefix("market-universe-")
        run_id_matches_filename = run_ids == {filename_run_id}
        valid_file = (
            capture_types == {"scheduled_after_close"}
            and len(session_dates) == 1
            and len(run_ids) == 1
            and metadata_complete
            and timestamp_valid
            and timestamp_session_match
            and run_id_matches_filename
            and invalid_codes == 0
            and duplicate_codes == 0
        )
        if not valid_file:
            invalid_files.append(path.name)
        if len(session_dates) == 1:
            dates.update(session_dates)
        all_codes.update(codes.dropna().tolist())
        file_audits.append({
            "file": path.name,
            "status": "valid" if valid_file else "invalid_provenance_or_identity",
            "rows": int(len(frame)),
            "capture_types": sorted(capture_types),
            "session_dates": sorted(session_dates),
            "run_ids": sorted(run_ids),
            "invalid_ins_code_rows": invalid_codes,
            "duplicate_ins_code_rows": duplicate_codes,
            "metadata_complete": metadata_complete,
            "timestamp_valid": timestamp_valid,
            "timestamp_matches_tehran_session": timestamp_session_match,
            "run_id_matches_filename": run_id_matches_filename,
        })

    parsed_dates = pd.to_datetime(sorted(dates), format="%Y%m%d", errors="coerce")
    valid_dates = [value for value in parsed_dates if not pd.isna(value)]
    span_days = (
        int((max(valid_dates) - min(valid_dates)).days)
        if len(valid_dates) >= 2 else 0
    )
    date_count = len(set(valid_dates))
    reasons = []
    if not files:
        reasons.append("no_archived_snapshot_files")
    if invalid_files:
        reasons.append("invalid_snapshot_provenance_or_identity")
    if date_count < minimum_unique_dates:
        reasons.append("insufficient_distinct_after_close_dates")
    if span_days < minimum_span_days:
        reasons.append("insufficient_calendar_span")
    ready = not reasons
    return {
        "status": "ready_for_point_in_time_reconstruction" if ready else "not_ready",
        "archive_readiness_only": True,
        "point_in_time_backtest_performed": False,
        "snapshot_files": int(len(files)),
        "valid_snapshot_files": int(sum(item.get("status") == "valid" for item in file_audits)),
        "invalid_snapshot_files": int(len(invalid_files)),
        "distinct_after_close_dates": int(date_count),
        "minimum_required_dates": int(minimum_unique_dates),
        "calendar_span_days": int(span_days),
        "minimum_required_span_days": int(minimum_span_days),
        "first_snapshot_date": min(dates) if dates else None,
        "last_snapshot_date": max(dates) if dates else None,
        "unique_instrument_codes_across_archive": int(len(all_codes)),
        "failure_reasons": reasons,
        "files": file_audits,
        "interpretation": (
            "Archive has sufficient date density and provenance to begin a point-in-time universe reconstruction; "
            "the reconstruction and historical signal membership test are still separate required steps."
            if ready else
            "Do not claim point-in-time universe validation. Continue collecting verified scheduled after-close snapshots."
        ),
    }
