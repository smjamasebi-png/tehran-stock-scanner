"""Resolve missing TSETMC metadata for market-3 suffix instruments."""
from __future__ import annotations

import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed

from data.market_classification import normalize_text


def enrich_market3_metadata(instruments: pd.DataFrame, lookup):
    """Fill missing cgrValCotTitle only from a search result with exact insCode.

    Fuzzy ticker matches are never accepted. Returns (enriched_frame, audit).
    """
    frame = instruments.copy()
    if "cgrValCotTitle" not in frame.columns:
        frame["cgrValCotTitle"] = None
    if "cgrValCot" not in frame.columns:
        frame["cgrValCot"] = None
    if "flowTitle" not in frame.columns:
        frame["flowTitle"] = None
    if "flow" not in frame.columns:
        frame["flow"] = None

    audit = {
        "source": "TSETMC Instrument/GetInstrumentSearch/{symbol}",
        "attempted": 0,
        "exact_ins_code_matches": 0,
        "metadata_titles_recovered": 0,
        "metadata_codes_recovered": 0,
        "metadata_records_recovered": 0,
        "no_exact_match": 0,
        "empty_metadata": 0,
        "errors": [],\n        "skipped_existing_metadata": 0,
    }
    targets = []
    for idx, row in frame.iterrows():
        symbol = normalize_text(row.get("symbol", "")).replace(" ", "")
        title_now = normalize_text(row.get("cgrValCotTitle", ""))
        group_now = normalize_text(row.get("cgrValCot", ""))
        if not symbol.endswith("3"):
            continue
        if title_now or group_now:
            audit["skipped_existing_metadata"] += 1
            continue
        ins_code = str(row.get("ins_code", "")).strip()
        if not ins_code or ins_code.lower() == "nan":
            audit["no_exact_match"] += 1
            continue
        targets.append((idx, row, symbol, ins_code))

    def perform_lookup(target):
        idx, row, symbol, ins_code = target
        try:
            candidates = lookup(symbol)
            if isinstance(candidates, pd.DataFrame):
                candidates = candidates.to_dict("records")
            exact = [
                item for item in (candidates or [])
                if str(item.get("insCode", item.get("ins_code", ""))).strip() == ins_code
            ]
            if len(exact) != 1:
                return idx, symbol, ins_code, None, "no_exact_match"
            item = exact[0]
            title = item.get("cgrValCotTitle")
            group_code = item.get("cgrValCot")
            if (title is None or not normalize_text(title)) and (group_code is None or not normalize_text(group_code)):
                return idx, symbol, ins_code, item, "empty_metadata"
            return idx, symbol, ins_code, item, "recovered"
        except Exception as exc:
            return idx, symbol, ins_code, None, f"error:{type(exc).__name__}: {exc}"

    # Bounded parallelism keeps 300+ per-symbol metadata lookups within the
    # scanner's 30-minute ceiling without flooding TSETMC.
    audit["attempted"] = len(targets)
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(perform_lookup, target) for target in targets]
        for future in as_completed(futures):
            idx, symbol, ins_code, item, status = future.result()
            if status == "recovered":
                frame.at[idx, "cgrValCotTitle"] = item.get("cgrValCotTitle")
                for column, source in (("cgrValCot", "cgrValCot"), ("flowTitle", "flowTitle"), ("flow", "flow")):
                    if item.get(source) is not None:
                        frame.at[idx, column] = item[source]
                audit["exact_ins_code_matches"] += 1
                audit["metadata_records_recovered"] += 1
                if item.get("cgrValCotTitle") is not None and normalize_text(item.get("cgrValCotTitle")):
                    audit["metadata_titles_recovered"] += 1
                if item.get("cgrValCot") is not None and normalize_text(item.get("cgrValCot")):
                    audit["metadata_codes_recovered"] += 1
            elif status == "no_exact_match":
                audit["no_exact_match"] += 1
            elif status == "empty_metadata":
                audit["exact_ins_code_matches"] += 1
                audit["empty_metadata"] += 1
            else:
                audit["errors"].append({
                    "symbol": symbol,
                    "ins_code": ins_code,
                    "error": status.removeprefix("error:"),
                })
    audit["status"] = (
        "complete" if audit["attempted"] == audit["metadata_records_recovered"]
        else "partial" if audit["metadata_records_recovered"] else "unavailable"
    )
    return frame, audit
