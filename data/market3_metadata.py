"""Resolve missing TSETMC market-group codes by exact instrument code."""
from __future__ import annotations

import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed

from data.market_classification import normalize_text


def _has_metadata_value(value) -> bool:
    """Return False for blank and TSETMC placeholder values."""
    normalized = normalize_text(value).strip().lower()
    return normalized not in {"", "-", "--", "-'", "—", "–", "null", "none", "nan", "n/a", "na"}


def enrich_market3_metadata(instruments: pd.DataFrame, lookup):
    """Fill missing market-group codes using Instrument/GetInstrumentInfo/{insCode}.

    TSETMC MarketWatch already supplies cgrValCot for many special-market rows.
    Its cgrValCotTitle is often only a placeholder (for example "-'"), and the
    InstrumentInfo endpoint may omit that title too. Since classification uses
    the verified group code, do not issue another request solely to recover a
    display title. Lookups are reserved for rows whose group code is missing.

    A lookup is accepted only when its own insCode equals the requested code;
    related/legacy code fields are never treated as identity matches.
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
        "metadata_title_status": "not_needed", "metadata_code_status": "not_needed",
        "marketwatch_codes_sufficient": 0,
        "marketwatch_title_unavailable_symbols": [],
        "empty_metadata": 0, "errors": [], "skipped_existing_metadata": 0,
        "missing_ins_code": 0,
    }
    targets = []
    for idx, row in frame.iterrows():
        symbol = normalize_text(row.get("symbol", "")).replace(" ", "")
        if not symbol.endswith("3"):
            continue

        has_title = _has_metadata_value(row.get("cgrValCotTitle", ""))
        has_group_code = _has_metadata_value(row.get("cgrValCot", ""))

        # A valid MarketWatch group code is sufficient for classification.
        # Avoid expensive/redundant InstrumentInfo calls when only its display
        # title is missing; the endpoint often omits that title as well.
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

    if audit["attempted"]:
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
