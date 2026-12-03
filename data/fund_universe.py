"""Explicit, user-approved Tehran fund universe with exact TSETMC IDs."""
from __future__ import annotations

import pandas as pd

# Exact ticker + insCode pairs verified against one unique MarketWatch row.
# Stock selection is deliberately fixed; do not auto-expand it from broad API results.
FIXED_FUNDS = (
    {"symbol": "اطلس", "ins_code": "11427939669935844", "name": "صندوق س.توسعه اطلس مفيد-س", "fund_name": "توسعه اطلس مفید", "fund_category": "equity"},
    {"symbol": "آگاس", "ins_code": "33887145736684266", "name": "صندوق س.هستي بخش آگاه-س", "fund_name": "هستی‌بخش آگاه", "fund_category": "equity"},
    {"symbol": "آساس", "ins_code": "66682662312253625", "name": "صندوق س.آسمان آرماني سهام-س", "fund_name": "آسمان آرمانی سهام", "fund_category": "equity"},
    {"symbol": "آتیمس", "ins_code": "22839330962768817", "name": "صندوق س.آرمان آتيه درخشان مس-س", "fund_name": "آرمان آتیه درخشان مس", "fund_category": "equity"},
    {"symbol": "ارزش", "ins_code": "43443105991896600", "name": "صندوق س ارزش آفرين بيدار-سهام", "fund_name": "ارزش‌آفرین بیدار", "fund_category": "equity"},
    {"symbol": "کاریس", "ins_code": "69067576215760005", "name": "صندوق س.سپند كاريزما-س", "fund_name": "سپند کاریزما", "fund_category": "equity"},
    {"symbol": "پالایش", "ins_code": "67675656072510693", "name": "صندوق پالايشي يكم-بخشي", "fund_name": "پالایشی یکم", "fund_category": "equity"},
    {"symbol": "جوانه کوچک", "ins_code": "67455383896188985", "name": "صندوق س.جوانه كوچك گندم-سهام", "fund_name": "جوانه کوچک", "fund_category": "equity"},
    {"symbol": "نهال", "ins_code": "12913156843322499", "name": "صندوق س.كالاي نوويرا", "fund_name": "صندوق کالای نوویرا", "fund_category": "saffron"},
    {"symbol": "سافرون", "ins_code": "51200575796028449", "name": "صندوق س.كالاي گنجينه زمين", "fund_name": "صندوق کالای گنجینه زمین", "fund_category": "saffron"},
    {"symbol": "اهرم", "ins_code": "17914401175772326", "name": "صندوق س سهامي كاريزما- اهرمي", "fund_name": "سهامی کاریزما اهرمی", "fund_category": "leveraged"},
    {"symbol": "دوایکس", "ins_code": "58108537439201620", "name": "ص.س.اهرمي شاخصي كيان-س", "fund_name": "اهرم شاخصی کیان", "fund_category": "leveraged"},
    {"symbol": "نارنج اهرم", "ins_code": "35831329532779850", "name": "ص.س. اهرمي نارنج-س", "fund_name": "اهرم نارنج", "fund_category": "leveraged"},
    {"symbol": "موج", "ins_code": "67141987086032267", "name": "ص.س.اهرمي موج فيروزه-س", "fund_name": "اهرم موج فیروزه", "fund_category": "leveraged"},
    {"symbol": "توان", "ins_code": "41927452991671109", "name": "صندوق س. اهرمي توان مفيد-س", "fund_name": "اهرم توان مفید", "fund_category": "leveraged"},
)


def _normalize_ticker(value) -> str:
    """Normalize Persian/Arabic ticker spelling without fuzzy matching."""
    import unicodedata

    text = unicodedata.normalize("NFKC", str(value or ""))
    text = text.replace("\u200c", "").replace("\u200f", "").replace("\u200e", "")
    text = text.translate(str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک"}))
    return " ".join(text.split())


def build_target_fund_universe(
    marketwatch: pd.DataFrame,
    fund_loader=None,
    instrument_search_loader=None,
) -> tuple[pd.DataFrame, dict]:
    """Build the fixed universe only when exact insCode AND ticker both match.

    No fuzzy name matching or inferred ID is permitted. A missing or mismatched
    ticker fails closed and is retained in the audit report.
    """
    columns = [
        "symbol", "ins_code", "name", "fund_name", "fund_type_code",
        "fund_category", "registration_number", "fund_source",
    ]
    watch = marketwatch.copy() if isinstance(marketwatch, pd.DataFrame) else pd.DataFrame()
    by_code = {}
    if not watch.empty and "ins_code" in watch.columns:
        for _, row in watch.iterrows():
            code = str(row.get("ins_code", "") or "").strip()
            if code and code.lower() != "nan":
                by_code.setdefault(code, []).append(row)

    output, missing, duplicates, mismatches, unverified = [], [], [], [], []
    for fund in FIXED_FUNDS:
        matches = by_code.get(fund["ins_code"], [])
        if len(matches) == 0:
            missing.append({"symbol": fund["symbol"], "ins_code": fund["ins_code"]})
            continue
        if len(matches) != 1:
            duplicates.append({"symbol": fund["symbol"], "ins_code": fund["ins_code"], "matches": len(matches)})
            continue
        row = matches[0]
        actual_symbol = row.get("symbol")
        if actual_symbol is None or not str(actual_symbol).strip() or str(actual_symbol).strip().lower() == "nan":
            unverified.append({"symbol": fund["symbol"], "ins_code": fund["ins_code"], "reason": "symbol_missing"})
            continue
        if _normalize_ticker(actual_symbol) != _normalize_ticker(fund["symbol"]):
            mismatches.append({
                "expected_symbol": fund["symbol"],
                "actual_symbol": str(actual_symbol),
                "ins_code": fund["ins_code"],
            })
            continue
        output.append({
            **fund,
            "name": str(row.get("name") or fund["name"]),
            "fund_type_code": None,
            "registration_number": None,
            "fund_source": "TSETMC_MarketWatch_exact_insCode_and_symbol",
        })

    result = pd.DataFrame(output, columns=columns)
    unmatched_count = len(missing) + len(duplicates) + len(mismatches) + len(unverified)
    audit = {
        "source": "TSETMC MarketWatch exact insCode and symbol",
        "selection_method": "fixed_user_approved_list_exact_code_and_ticker",
        "fixed_target_count": len(FIXED_FUNDS),
        "included_by_type": {
            "equity": int((result["fund_category"] == "equity").sum()) if not result.empty else 0,
            "leveraged": int((result["fund_category"] == "leveraged").sum()) if not result.empty else 0,
            "saffron": int((result["fund_category"] == "saffron").sum()) if not result.empty else 0,
        },
        "included_count": int(len(result)),
        "missing_from_marketwatch": missing,
        "duplicate_ins_code_matches": duplicates,
        "symbol_mismatches": mismatches,
        "symbol_unverified": unverified,
        "unmatched_count": unmatched_count,
        "errors": [],
        "status": "available" if len(result) == len(FIXED_FUNDS) else ("partial" if len(result) else "unavailable"),
        "leveraged_note": "Five exact leveraged funds are fixed; رشد is excluded pending proof that it is leveraged.",
    }
    return result, audit
