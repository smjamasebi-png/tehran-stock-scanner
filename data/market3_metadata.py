"""Resolve missing TSETMC metadata by the exact instrument code."""
from __future__ import annotations

import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed

from data.market_classification import normalize_text


def _has_metadata_value(value) -> bool:
    """Return False for blank and TSETMC placeholder values."""
    normalized = normalize_text(value).strip().lower()
    return normalized not in {"", "-", "--", "-'", "—", "–", "null", "none", "nan", "n/a", "na"}


def enrich_market3_metadata(instruments: pd.DataFrame, lookup):
    """Fill market metadata using Instrument/GetInstrumentInfo/{insCode}.

    The lookup is keyed by exact ins_code. A response is accepted only when
    its own insCode equals the requested code; related/legacy code fields are
    never treated as identity matches.
    """
    frame = instruments.copy()
    for column in ("cgrValCotTitle", "cgrValCot", "flowTitle", "flow"):
        if column not in frame.columns:
            frame[column] = None

    audit = {
        "source": "TSETMC Instrument/GetInstrumentInfo/{insCode}",
        "attempted": 0, "exact_ins_code_matches": 0,
        "metadata_titles_recovered": 0, "metadata_codes_recovered": 0,
        "metadata_records_recovered": 0, "no_exact_match": 0,
        "metadata_titles_unavailable": 0, "metadata_titles_unavailable_symbols": [],
        "metadata_title_status": "unavailable", "metadata_code_status": "unavailable",
        "empty_metadata": 0, "errors": [], "skipped_existing_metadata": 0,
        "missing_ins_code": 0,
    }
    targets = []
    for idx, row in frame.iterrows():
        symbol = normalize_text(row.get("symbol", "")).replace(" ", "")
        if not symbol.endswith("3"):
            continue
        # A partial record is still incomplete: recover a missing title when
        # the group code exists, and recover a missing code when the title exists.
        # Skip only when both classification fields are already populated.
        if _has_metadata_value(row.get("cgrValCotTitle", "")) and _has_metadata_value(row.get("cgrValCot", "")):
            audit["skipped_existing_metadata"] += 1
            continue
        ins_code = str(row.get("ins_code", "")).strip()
        if not ins_code or ins_code.lower() == "nan" or not ins_code.isdigit():
            audit["missing_ins_code"] += 1
            continue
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
                for column in ("cgrValCotTitle", "cgrValCot", "flowTitle", "flow"):
                    if item.get(column) is not None:
                        frame.at[idx, column] = item.get(column)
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
    audit["status"] = (
        "complete" if audit["attempted"] == audit["metadata_records_recovered"]
        else "partial" if audit["metadata_records_recovered"] else "unavailable"
    )
    audit["metadata_title_status"] = (
        "complete" if audit["attempted"] == audit["metadata_titles_recovered"]
        else "partial" if audit["metadata_titles_recovered"] else "unavailable"
    )
    audit["metadata_code_status"] = (
        "complete" if audit["attempted"] == audit["metadata_codes_recovered"]
        else "partial" if audit["metadata_codes_recovered"] else "unavailable"
    )
    audit["metadata_titles_unavailable_symbols"] = sorted(set(audit["metadata_titles_unavailable_symbols"]))
    return frame, audit
