"""Conservative classification of market-3 suffix instruments.

Only explicit TSETMC market metadata or a user-confirmed override can classify
an instrument as TAL. Ambiguous suffix-3 rows are retained in a separate audit
universe and are never silently scored as regular shares.
"""
from __future__ import annotations

import pandas as pd

CONFIRMED_TAL_SYMBOLS = {"کاذر3"}
TAL_TITLE_MARKERS = ("معاملات پایانی", "معاملات پاياني", "tal")
REGULAR_MARKET_GROUP_CODES = {"N1", "N2", "F1", "F2"}
THIRD_MARKET_GROUP_CODES = {"N3", "F3"}

REGULAR_TITLE_MARKERS = (
    "معاملات پیوسته", "معاملات پيوسته", "تابلوی اصلی", "تابلوي اصلي",
    "بازار اول", "بازار دوم", "بازار پایه", "بازار پايه",
)


def normalize_text(value) -> str:
    if value is None or pd.isna(value):
        value = ""
    text = str(value).strip().replace("ي", "ی").replace("ك", "ک")
    return text.translate(str.maketrans({"۳": "3", "٣": "3", "۰": "0", "٠": "0"}))


def classify_market3_instruments(instruments: pd.DataFrame):
    """Return (regular, confirmed_tal, unresolved_suffix3, audit)."""
    frame = instruments.copy() if isinstance(instruments, pd.DataFrame) else pd.DataFrame()
    if frame.empty:
        empty = frame.copy()
        return empty, empty, empty, {
            "common_stock_count": 0, "regular_count": 0, "confirmed_tal_count": 0,
            "unresolved_suffix3_count": 0, "confirmed_tal_symbols": [],
            "unresolved_suffix3_symbols": [], "unrecognized_market_group_codes": [],
            "unrecognized_market_group_code_symbols": {},
            "classification_method": "explicit_metadata_and_verified_override",
        }

    regular_idx, tal_idx, unresolved_idx = [], [], []
    for idx, row in frame.iterrows():
        symbol = normalize_text(row.get("symbol", ""))
        if not symbol.endswith("3"):
            regular_idx.append(idx)
            continue
        normalized_symbol = symbol.replace(" ", "")
        title = normalize_text(row.get("cgrValCotTitle", "")).lower()
        market_group = normalize_text(row.get("cgrValCot", "")).upper()
        # Broad flow codes (1/2/4) identify an exchange segment, not whether
        # a suffix-3 row is a regular continuous-market ticker.
        if normalized_symbol in CONFIRMED_TAL_SYMBOLS or any(marker in title for marker in TAL_TITLE_MARKERS):
            tal_idx.append(idx)
        elif market_group in REGULAR_MARKET_GROUP_CODES:
            regular_idx.append(idx)
        elif market_group in THIRD_MARKET_GROUP_CODES:
            unresolved_idx.append(idx)
        elif any(marker in title for marker in REGULAR_TITLE_MARKERS):
            regular_idx.append(idx)
        else:
            unresolved_idx.append(idx)

    regular = frame.loc[regular_idx].copy().reset_index(drop=True)
    tal = frame.loc[tal_idx].copy().reset_index(drop=True)
    unresolved = frame.loc[unresolved_idx].copy().reset_index(drop=True)
    audit = {
        "common_stock_count": int(len(frame)),
        "regular_count": int(len(regular)),
        "confirmed_tal_count": int(len(tal)),
        "unresolved_suffix3_count": int(len(unresolved)),
        "confirmed_tal_symbols": sorted(tal.get("symbol", pd.Series(dtype=str)).astype(str).tolist()),
        "unresolved_suffix3_symbols": sorted(unresolved.get("symbol", pd.Series(dtype=str)).astype(str).tolist()),
        "classification_method": "explicit_metadata_and_verified_override",
        "user_confirmed_tal_overrides": sorted(CONFIRMED_TAL_SYMBOLS),
        "tal_title_markers": list(TAL_TITLE_MARKERS),
        "regular_title_markers": list(REGULAR_TITLE_MARKERS),
        "unresolved_market_group_codes": sorted(set(
            normalize_text(value).upper() for value in unresolved.get("cgrValCot", pd.Series(dtype=str)).tolist() if normalize_text(value)
        )),
        "third_market_group_codes": sorted(THIRD_MARKET_GROUP_CODES),
        "unrecognized_market_group_codes": sorted(set(
            normalize_text(value).upper()
            for value in unresolved.get("cgrValCot", pd.Series(dtype=str)).tolist()
            if normalize_text(value)
        ) - THIRD_MARKET_GROUP_CODES),
        "unrecognized_market_group_code_symbols": {
            code: sorted(unresolved.loc[
                unresolved.get("cgrValCot", pd.Series(index=unresolved.index, dtype=str)).map(
                    lambda value: normalize_text(value).upper() == code
                ), "symbol"
            ].astype(str).tolist())
            for code in sorted(set(
                normalize_text(value).upper()
                for value in unresolved.get("cgrValCot", pd.Series(dtype=str)).tolist()
                if normalize_text(value)
            ) - THIRD_MARKET_GROUP_CODES)
        },
    }
    return regular, tal, unresolved, audit
