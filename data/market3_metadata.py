"""Resolve missing TSETMC market-group codes by exact instrument code.

Verified metadata is cached by immutable TSETMC insCode, never by ticker text.
The cache is an optimization only: expired, malformed, or identity-mismatched
records are ignored and the exact-code endpoint remains the source of truth.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

from data.market_classification import normalize_text


CACHE_VERSION = 1
DEFAULT_CACHE_TTL_DAYS = 14
CACHE_FIELDS = ("cgrValCotTitle", "cgrValCot", "flowTitle", "flow")


def _has_metadata_value(value) -> bool:
    """Return False for blank and TSETMC placeholder values."""
    normalized = normalize_text(value).strip().lower()
    return normalized not in {"", "-", "--", "-'", "—", "–", "null", "none", "nan", "n/a", "na"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _load_verified_cache(cache_path: Path | None, ttl_days: int, now: datetime):
    """Load unexpired records keyed by exact insCode; reject malformed records."""
    if cache_path is None or not cache_path.is_file():
        return {}, 0, 0
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}, 0, 0
    if not isinstance(payload, dict) or payload.get("schema_version") != CACHE_VERSION:
        return {}, 0, 0
    records = payload.get("records")
    if not isinstance(records, dict):
        return {}, 0, 0

    valid, expired = {}, 0
    for requested_code, record in records.items():
        code = str(requested_code).strip()
        if not code.isdigit() or not isinstance(record, dict):
            continue
        metadata = record.get("metadata")
        cached_at = record.get("cached_at_utc")
        if not isinstance(metadata, dict):
            continue
        returned_code = str(metadata.get("insCode", metadata.get("ins_code", ""))).strip()
        if returned_code != code:
            continue
        try:
            timestamp = datetime.fromisoformat(str(cached_at).replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        if now - timestamp > timedelta(days=ttl_days):
            expired += 1
            continue
        if not any(_has_metadata_value(metadata.get(field)) for field in CACHE_FIELDS):
            continue
        valid[code] = record
    return valid, expired, len(records)


def _save_verified_cache(cache_path: Path | None, records: dict, now: datetime, ttl_days: int) -> int:
    """Atomically persist only exact-code records with usable classification metadata."""
    if cache_path is None:
        return 0
    retained = {}
    for code, record in records.items():
        if not str(code).isdigit() or not isinstance(record, dict):
            continue
        metadata = record.get("metadata")
        if not isinstance(metadata, dict):
            continue
        returned_code = str(metadata.get("insCode", metadata.get("ins_code", ""))).strip()
        if returned_code != str(code):
            continue
        if not _has_metadata_value(metadata.get("cgrValCot")) and not _has_metadata_value(metadata.get("cgrValCotTitle")):
            continue
        retained[str(code)] = record

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": CACHE_VERSION,
        "updated_at_utc": now.isoformat(),
        "cache_ttl_days": ttl_days,
        "identity_key": "exact_tsetmc_insCode",
        "records": retained,
    }
    temporary = cache_path.with_suffix(cache_path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(cache_path)
    return len(retained)


def enrich_market3_metadata(
    instruments: pd.DataFrame,
    lookup,
    *,
    cache_path: str | Path | None = None,
    cache_ttl_days: int = DEFAULT_CACHE_TTL_DAYS,
):
    """Fill missing market-group codes, using a bounded-TTL exact-insCode cache.

    MarketWatch group codes are used directly when present. For missing codes,
    an unexpired cache record is accepted only if its embedded insCode exactly
    matches the requested code. Remaining rows are resolved through
    Instrument/GetInstrumentInfo/{insCode}; ticker names and related/legacy
    instrument codes are never used as identity fallbacks.
    """
    if not isinstance(cache_ttl_days, int) or cache_ttl_days < 1:
        raise ValueError("cache_ttl_days must be a positive integer")
    frame = instruments.copy()
    for column in CACHE_FIELDS:
        if column not in frame.columns:
            frame[column] = None

    cache_file = Path(cache_path) if cache_path is not None else None
    now = _utc_now()
    cached_records, expired_count, raw_cache_count = _load_verified_cache(
        cache_file, cache_ttl_days, now
    )
    updated_records = dict(cached_records)

    audit = {
        "source": "TSETMC Instrument/GetInstrumentInfo/{insCode}",
        "attempted": 0, "exact_ins_code_matches": 0,
        "metadata_titles_recovered": 0, "metadata_codes_recovered": 0,
        "metadata_records_recovered": 0, "no_exact_match": 0,
        "metadata_titles_unavailable": 0, "metadata_titles_unavailable_symbols": [],
        "metadata_title_status": "not_needed", "metadata_code_status": "not_needed",
        "marketwatch_codes_sufficient": 0,
        "marketwatch_title_unavailable_symbols": [],
        "empty_metadata": 0, "errors": [], "skipped_existing_metadata": 0,
        "missing_ins_code": 0,
        "cache_hits": 0, "cache_misses": 0, "cache_expired_records": expired_count,
        "cache_records_loaded": len(cached_records), "cache_records_before_validation": raw_cache_count,
        "cache_ttl_days": cache_ttl_days, "cache_identity_key": "exact_tsetmc_insCode",
        "cache_path": str(cache_file) if cache_file is not None else None,
    }
    targets = []
    for idx, row in frame.iterrows():
        symbol = normalize_text(row.get("symbol", "")).replace(" ", "")
        if not symbol.endswith("3"):
            continue

        has_title = _has_metadata_value(row.get("cgrValCotTitle", ""))
        has_group_code = _has_metadata_value(row.get("cgrValCot", ""))
        if has_group_code:
            if has_title:
                audit["skipped_existing_metadata"] += 1
            else:
                audit["marketwatch_codes_sufficient"] += 1
                audit["metadata_titles_unavailable"] += 1
                audit["metadata_titles_unavailable_symbols"].append(symbol)
                audit["marketwatch_title_unavailable_symbols"].append(symbol)
            continue

        ins_code = str(row.get("ins_code", "")).strip()
        if not ins_code or ins_code.lower() == "nan" or not ins_code.isdigit():
            audit["missing_ins_code"] += 1
            continue

        record = cached_records.get(ins_code)
        if record is not None:
            metadata = record["metadata"]
            # Exact identity is checked again at point of use; never trust the
            # ticker snapshot stored in cache to map one instrument to another.
            if str(metadata.get("insCode", metadata.get("ins_code", ""))).strip() == ins_code:
                for column in CACHE_FIELDS:
                    if metadata.get(column) is not None:
                        frame.at[idx, column] = metadata.get(column)
                audit["cache_hits"] += 1
                audit["exact_ins_code_matches"] += 1
                audit["metadata_records_recovered"] += 1
                if _has_metadata_value(metadata.get("cgrValCotTitle")):
                    audit["metadata_titles_recovered"] += 1
                else:
                    audit["metadata_titles_unavailable"] += 1
                    audit["metadata_titles_unavailable_symbols"].append(symbol)
                if _has_metadata_value(metadata.get("cgrValCot")):
                    audit["metadata_codes_recovered"] += 1
                continue
        audit["cache_misses"] += 1
        targets.append((idx, symbol, ins_code))

    def perform_lookup(target):
        idx, symbol, ins_code = target
        try:
            item = lookup(ins_code)
            if not isinstance(item, dict):
                return idx, symbol, ins_code, None, "no_exact_match"
            returned_code = str(item.get("insCode", item.get("ins_code", ""))).strip()
            if returned_code != ins_code:
                return idx, symbol, ins_code, None, "no_exact_match"
            if not _has_metadata_value(item.get("cgrValCotTitle")) and not _has_metadata_value(item.get("cgrValCot")):
                return idx, symbol, ins_code, item, "empty_metadata"
            return idx, symbol, ins_code, item, "recovered"
        except Exception as exc:
            return idx, symbol, ins_code, None, f"error:{type(exc).__name__}: {exc}"

    audit["attempted"] = len(targets)
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(perform_lookup, target) for target in targets]
        for future in as_completed(futures):
            idx, symbol, ins_code, item, status = future.result()
            if status == "recovered":
                audit["exact_ins_code_matches"] += 1
                audit["metadata_records_recovered"] += 1
                for column in CACHE_FIELDS:
                    if item.get(column) is not None:
                        frame.at[idx, column] = item.get(column)
                updated_records[ins_code] = {
                    "cached_at_utc": now.isoformat(),
                    "symbol_snapshot": symbol,
                    "metadata": {**{field: item.get(field) for field in CACHE_FIELDS}, "insCode": ins_code},
                }
                if _has_metadata_value(item.get("cgrValCotTitle")):
                    audit["metadata_titles_recovered"] += 1
                else:
                    audit["metadata_titles_unavailable"] += 1
                    audit["metadata_titles_unavailable_symbols"].append(symbol)
                if _has_metadata_value(item.get("cgrValCot")):
                    audit["metadata_codes_recovered"] += 1
            elif status == "empty_metadata":
                audit["exact_ins_code_matches"] += 1
                audit["empty_metadata"] += 1
                audit["metadata_titles_unavailable"] += 1
                audit["metadata_titles_unavailable_symbols"].append(symbol)
            elif status == "no_exact_match":
                audit["no_exact_match"] += 1
            else:
                audit["errors"].append({
                    "symbol": symbol, "ins_code": ins_code,
                    "error": status.removeprefix("error:"),
                })

    audit["cache_records_saved"] = _save_verified_cache(cache_file, updated_records, now, cache_ttl_days)
    total_targets = len(targets) + audit["cache_hits"]
    if total_targets:
        audit["status"] = (
            "complete" if audit["metadata_records_recovered"] == total_targets
            else "partial" if audit["metadata_records_recovered"] else "unavailable"
        )
        audit["metadata_title_status"] = (
            "complete" if audit["metadata_titles_recovered"] == total_targets
            else "partial" if audit["metadata_titles_recovered"] else "unavailable"
        )
        audit["metadata_code_status"] = (
            "complete" if audit["metadata_codes_recovered"] == total_targets
            else "partial" if audit["metadata_codes_recovered"] else "unavailable"
        )
    else:
        audit["status"] = (
            "marketwatch_codes_sufficient"
            if audit["marketwatch_codes_sufficient"] and not audit["missing_ins_code"]
            else "unavailable" if audit["missing_ins_code"] else "not_needed"
        )
        audit["metadata_title_status"] = (
            "not_provided_by_marketwatch" if audit["marketwatch_codes_sufficient"]
            else "not_needed"
        )
        audit["metadata_code_status"] = (
            "available_from_marketwatch" if audit["marketwatch_codes_sufficient"]
            else "not_needed"
        )

    audit["metadata_titles_unavailable_symbols"] = sorted(set(audit["metadata_titles_unavailable_symbols"]))
    audit["marketwatch_title_unavailable_symbols"] = sorted(set(audit["marketwatch_title_unavailable_symbols"]))
    return frame, audit
