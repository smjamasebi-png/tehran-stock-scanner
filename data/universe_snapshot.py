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
