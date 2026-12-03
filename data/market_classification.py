"""Conservative separation of regular shares and special trading variants.

Suffixes are not treated as independent common stocks when an exact base
symbol exists in the same TSETMC common-stock snapshot. The user-confirmed
TAL override is retained separately; odd-lot, compensation and block variants
are kept in their own audit files and never double-counted in regular scoring.
"""
from __future__ import annotations

import pandas as pd

CONFIRMED_TAL_SYMBOLS = {"کاذر3"}
TAL_TITLE_MARKERS = ("معاملات پایانی", "معاملات پاياني", "tal")
REGULAR_MARKET_GROUP_CODES = {"N1", "N2", "F1", "F2"}
COMPENSATION_MARKET_GROUP_CODES = {"F3", "G3"}
THIRD_MARKET_GROUP_CODES = {"N3"}

REGULAR_TITLE_MARKERS = (
    "معاملات پیوسته", "معاملات پيوسته", "تابلوی اصلی", "تابلوي اصلي",
    "بازار اول", "بازار دوم", "بازار پایه", "بازار پايه",
)
COMPENSATION_TITLE_MARKERS = ("بازار معاملات جبرانی", "بازار معاملات جبراني")


def normalize_text(value) -> str:
    if value is None or pd.isna(value):
        value = ""
    text = str(value).strip().replace("ي", "ی").replace("ك", "ک")
    return text.translate(str.maketrans({"۳": "3", "٣": "3", "۰": "0", "٠": "0"}))


def classify_market3_instruments(instruments: pd.DataFrame):
    """Return (regular, confirmed_tal, special_variants, audit).

    A suffix-2/3/4 instrument with an exact base-symbol match is treated as a
    separate trading variant, not as a second independent equity. F3/G3
    suffix-3 rows are classified as compensation-market variants. Ambiguous
    variants remain visible in the unresolved audit rather than being scored.
    """
    frame = instruments.copy() if isinstance(instruments, pd.DataFrame) else pd.DataFrame()
    empty = frame.iloc[0:0].copy()
    if frame.empty:
        return empty, empty, empty, {
            "common_stock_count": 0, "regular_count": 0, "confirmed_tal_count": 0,
            "special_market_variant_count": 0, "odd_lot_variant_count": 0,
            "compensation_market_variant_count": 0, "block_trade_variant_count": 0,
            "suffix3_variant_subtype_unverified_count": 0,
            "unresolved_special_variant_count": 0, "unresolved_suffix3_count": 0,
            "confirmed_tal_symbols": [], "special_market_variant_symbols": [],
            "unresolved_suffix3_symbols": [], "unrecognized_market_group_codes": [],
            "classification_method": "exact_base_symbol_match_market_group_codes_and_verified_user_override",
        }

    symbols = {normalize_text(value).replace(" ", "") for value in frame.get("symbol", pd.Series(dtype=str)).tolist()}
    regular_idx, tal_idx = [], []
    special_rows = []

    for idx, row in frame.iterrows():
        symbol = normalize_text(row.get("symbol", "")).replace(" ", "")
        if not symbol:
            regular_idx.append(idx)
            continue

        suffix = symbol[-1] if symbol[-1] in {"2", "3", "4"} else ""
        if not suffix:
            regular_idx.append(idx)
            continue

        base_symbol = symbol[:-1]
        base_match = bool(base_symbol and base_symbol in symbols)
        title = normalize_text(row.get("cgrValCotTitle", "")).lower()
        market_group = normalize_text(row.get("cgrValCot", "")).upper()

        if suffix == "3" and (
            symbol in {normalize_text(item).replace(" ", "") for item in CONFIRMED_TAL_SYMBOLS}
            or any(marker in title for marker in TAL_TITLE_MARKERS)
        ):
            tal_idx.append(idx)
            continue

        if suffix == "3" and (
            market_group in REGULAR_MARKET_GROUP_CODES
            or any(marker in title for marker in REGULAR_TITLE_MARKERS)
        ):
            regular_idx.append(idx)
            continue

        classification = None
        if suffix == "2" and base_match:
            classification = "odd_lot_variant"
        elif suffix == "4" and base_match:
            classification = "block_trade_variant"
        elif suffix == "3" and base_match and (
            market_group in COMPENSATION_MARKET_GROUP_CODES
            or any(marker in title for marker in COMPENSATION_TITLE_MARKERS)
        ):
            classification = "compensation_market_variant"
        elif suffix == "3" and base_match:
            classification = "suffix3_variant_subtype_unverified"
        else:
            classification = "unresolved_special_variant"

        record = row.to_dict()
        record["base_symbol"] = base_symbol
        record["base_symbol_match"] = base_match
        record["special_market_classification"] = classification
        record["source_market_group_code"] = market_group or None
        special_rows.append(record)

    regular = frame.loc[regular_idx].copy().reset_index(drop=True)
    tal = frame.loc[tal_idx].copy().reset_index(drop=True)
    special = pd.DataFrame(special_rows)
    if special.empty:
        special = frame.iloc[0:0].copy()
        special["base_symbol"] = pd.Series(dtype=str)
        special["base_symbol_match"] = pd.Series(dtype=bool)
        special["special_market_classification"] = pd.Series(dtype=str)
        special["source_market_group_code"] = pd.Series(dtype=str)

    counts = special.get("special_market_classification", pd.Series(dtype=str)).value_counts().to_dict()
    unresolved = special[special.get(
        "special_market_classification", pd.Series(index=special.index, dtype=str)
    ).eq("unresolved_special_variant")].copy()
    unresolved_suffix3 = special[
        special.get("symbol", pd.Series(index=special.index, dtype=str)).astype(str).map(
            lambda value: normalize_text(value).endswith("3")
        )
        & special.get("special_market_classification", pd.Series(index=special.index, dtype=str)).isin(
            ["suffix3_variant_subtype_unverified", "unresolved_special_variant"]
        )
    ]

    audit = {
        "common_stock_count": int(len(frame)),
        "regular_count": int(len(regular)),
        "confirmed_tal_count": int(len(tal)),
        "special_market_variant_count": int(len(special)),
        "odd_lot_variant_count": int(counts.get("odd_lot_variant", 0)),
        "compensation_market_variant_count": int(counts.get("compensation_market_variant", 0)),
        "block_trade_variant_count": int(counts.get("block_trade_variant", 0)),
        "suffix3_variant_subtype_unverified_count": int(counts.get("suffix3_variant_subtype_unverified", 0)),
        "unresolved_special_variant_count": int(len(unresolved)),
        "unresolved_suffix3_count": int(len(unresolved_suffix3)),
        "confirmed_tal_symbols": sorted(tal.get("symbol", pd.Series(dtype=str)).astype(str).tolist()),
        "special_market_variant_symbols": sorted(special.get("symbol", pd.Series(dtype=str)).astype(str).tolist()),
        "unresolved_suffix3_symbols": sorted(unresolved_suffix3.get("symbol", pd.Series(dtype=str)).astype(str).tolist()),
        "classification_method": "exact_base_symbol_match_market_group_codes_and_verified_user_override",
        "user_confirmed_tal_overrides": sorted(CONFIRMED_TAL_SYMBOLS),
        "tal_title_markers": list(TAL_TITLE_MARKERS),
        "regular_title_markers": list(REGULAR_TITLE_MARKERS),
        "compensation_market_group_codes": sorted(COMPENSATION_MARKET_GROUP_CODES),
        "third_market_group_codes": sorted(THIRD_MARKET_GROUP_CODES),
        "unrecognized_market_group_codes": sorted(set(
            normalize_text(value).upper()
            for value in unresolved.get("cgrValCot", pd.Series(dtype=str)).tolist()
            if normalize_text(value)
        ) - REGULAR_MARKET_GROUP_CODES - COMPENSATION_MARKET_GROUP_CODES - THIRD_MARKET_GROUP_CODES),
    }
    return regular, tal, special.reset_index(drop=True), audit
