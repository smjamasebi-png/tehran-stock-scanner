"""Conservative fund universe built from TSETMC's dedicated Fund API."""
from __future__ import annotations

import pandas as pd

from data.market_data import get_funds_by_type, get_instrument_search


def _normalize(value) -> str:
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        value = ""
    text = str(value).strip().replace("ي", "ی").replace("ك", "ک")
    text = "".join(text.split())
    return text.translate(str.maketrans({
        "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4",
        "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
        "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
        "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
    }))


def _first(row: dict, names: tuple[str, ...]):
    for name in names:
        value = row.get(name)
        if value is None:
            continue
        try:
            if pd.isna(value):
                continue
        except (TypeError, ValueError):
            pass
        if str(value).strip():
            return value
    return None


def build_target_fund_universe(
    marketwatch: pd.DataFrame,
    fund_loader=get_funds_by_type,
    instrument_search_loader=get_instrument_search,
) -> tuple[pd.DataFrame, dict]:
    """Build only stock, leveraged and saffron funds from TSETMC Fund API.

    TSETMC Fund/GetFunds type 6 identifies stock funds and type 5 identifies
    commodity funds. Leveraged funds are the stock-fund records whose name
    explicitly contains اهرم; saffron funds are the commodity-fund records
    whose name explicitly contains زعفران. Other commodity categories are
    deliberately excluded.
    """
    output = []
    audit = {
        "source": "TSETMC /Fund/GetFunds/{type}",
        "source_types": {"6": "stock", "5": "commodity"},
        "records_by_type": {"6": 0, "5": 0},
        "included_by_type": {"equity": 0, "leveraged": 0, "saffron": 0},
        "equity_fund_limit": 10,
        "equity_selection_rule": "top_10_by_marketwatch_trade_count_then_traded_value",
        "equity_candidates_ranked": [],
        "equity_candidates_excluded_beyond_limit": [],
        "equity_candidates_without_liquidity": [],
        "excluded_non_saffron_commodity": 0,
        "unmatched_records": [],
        "errors": [],
        "instrument_search_requests": 0,
        "instrument_search_errors": [],
        "classification_method": "dedicated_fund_api_type_plus_explicit_name_keyword",
    }

    watch = marketwatch.copy() if isinstance(marketwatch, pd.DataFrame) else pd.DataFrame()
    by_code = {}
    by_name = {}
    by_symbol = {}
    if not watch.empty:
        for _, item in watch.iterrows():
            code = str(item.get("ins_code", "") or "").strip()
            if not code or code.lower() == "nan":
                continue
            by_code[code] = item
            normalized_name = _normalize(item.get("name", ""))
            normalized_symbol = _normalize(item.get("symbol", ""))
            if normalized_name:
                by_name.setdefault(normalized_name, []).append(item)
            if normalized_symbol:
                by_symbol.setdefault(normalized_symbol, []).append(item)

    for type_code in (6, 5):
        try:
            frame = fund_loader(type_code)
            if frame is None:
                frame = pd.DataFrame()
            if not isinstance(frame, pd.DataFrame):
                frame = pd.DataFrame(frame)
        except Exception as exc:
            audit["errors"].append({
                "fund_type": type_code,
                "error": f"{type(exc).__name__}: {exc}",
            })
            continue

        audit["records_by_type"][str(type_code)] = int(len(frame))
        for _, source in frame.iterrows():
            row = source.to_dict()
            fund_name = _first(row, (
                "mfName", "FundName", "fundName", "name", "lVal30", "lVal18AFC"
            ))
            fund_name = str(fund_name or "").strip()
            source_symbol = _first(row, ("lVal18AFC", "symbol", "ticker", "l18"))
            source_code = _first(row, ("insCode", "ins_code", "inscode"))
            code = str(source_code or "").strip()
            normalized_name = _normalize(fund_name)
            normalized_symbol = _normalize(source_symbol or "")

            if type_code == 5:
                if "زعفران" not in normalized_name and "زعفران" not in normalized_symbol:
                    audit["excluded_non_saffron_commodity"] += 1
                    continue
                category = "saffron"
            else:
                category = "leveraged" if "اهرم" in normalized_name or "اهرم" in normalized_symbol else "equity"

            matched = by_code.get(code) if code else None
            if matched is None and normalized_symbol:
                matches = by_symbol.get(normalized_symbol, [])
                if len(matches) == 1:
                    matched = matches[0]
                elif len(matches) > 1:
                    matches = []
            if matched is None and normalized_name:
                matches = by_name.get(normalized_name, [])
                if len(matches) == 1:
                    matched = matches[0]
                elif len(matches) > 1:
                    matches = []

            if matched is not None:
                code = str(matched.get("ins_code", code) or code).strip()
                symbol = str(matched.get("symbol", source_symbol or fund_name) or fund_name).strip()
                market_name = str(matched.get("name", fund_name) or fund_name).strip()
            else:
                symbol = str(source_symbol or fund_name or code).strip()
                market_name = fund_name

            # Fund registry rows commonly identify a fund by mfName/regNo
            # rather than market insCode. Use strict exact-name instrument
            # search as fallback; never accept fuzzy matches.
            if not code and fund_name:
                try:
                    audit["instrument_search_requests"] += 1
                    searched = instrument_search_loader(fund_name)
                    if searched is not None and not searched.empty:
                        exact = searched[
                            searched.apply(
                                lambda item: _normalize(item.get("lVal30", "")) == normalized_name,
                                axis=1,
                            )
                        ]
                        exact_codes = exact.get("insCode", pd.Series(dtype=str)).dropna().astype(str).unique()
                        if len(exact_codes) == 1:
                            selected = exact.iloc[0]
                            code = str(selected.get("insCode", "")).strip()
                            symbol = str(selected.get("lVal18AFC", symbol) or symbol).strip()
                            market_name = str(selected.get("lVal30", market_name) or market_name).strip()
                except Exception as exc:
                    audit["instrument_search_errors"].append({
                        "fund_name": fund_name,
                        "error": f"{type(exc).__name__}: {exc}",
                    })

            if not code:
                audit["unmatched_records"].append({
                    "fund_type": type_code,
                    "fund_name": fund_name,
                    "reason": "no_ins_code_and_no_unique_marketwatch_match",
                })
                continue

            output.append({
                "symbol": symbol or code,
                "ins_code": code,
                "name": market_name,
                "fund_name": fund_name,
                "fund_type_code": type_code,
                "fund_category": category,
                "registration_number": _first(row, ("regNo", "registrationNumber", "reg_no")),
                "fund_source": "TSETMC_Fund_GetFunds",
            })
            audit["included_by_type"][category] += 1

    if output:
        # Keep every verified leveraged and saffron fund, but limit ordinary
        # equity funds to the ten most actively traded listed units. Rank by
        # transaction count first ("پرتراکنش"), then traded value as tie-breaker.
        # Missing live liquidity is not treated as zero or guessed.
        unique_output = pd.DataFrame(output).drop_duplicates(subset=["ins_code"], keep="first")
        liquidity = {}
        if not watch.empty:
            for _, item in watch.iterrows():
                code = str(item.get("ins_code", "") or "").strip()
                if not code or code.lower() == "nan":
                    continue
                trades = pd.to_numeric(pd.Series([item.get("trades")]), errors="coerce").iloc[0]
                value = pd.to_numeric(pd.Series([item.get("value")]), errors="coerce").iloc[0]
                liquidity[code] = {
                    "trades": float(trades) if pd.notna(trades) and trades >= 0 else None,
                    "value": float(value) if pd.notna(value) and value >= 0 else None,
                }

        equity = unique_output[unique_output["fund_category"] == "equity"].copy()
        equity["_trades"] = equity["ins_code"].map(lambda code: liquidity.get(str(code), {}).get("trades"))
        equity["_value"] = equity["ins_code"].map(lambda code: liquidity.get(str(code), {}).get("value"))
        audit["equity_candidates_without_liquidity"] = [
            {"symbol": row["symbol"], "ins_code": row["ins_code"]}
            for _, row in equity[equity["_trades"].isna()].iterrows()
        ]
        ranked = equity[equity["_trades"].notna()].sort_values(
            ["_trades", "_value"], ascending=[False, False], na_position="last"
        )
        selected_equity = ranked.head(10).copy()
        excluded_equity = ranked.iloc[10:].copy()
        audit["equity_candidates_ranked"] = [
            {"symbol": row["symbol"], "ins_code": row["ins_code"],
             "trades": row["_trades"], "traded_value": row["_value"], "rank": rank}
            for rank, (_, row) in enumerate(selected_equity.iterrows(), start=1)
        ]
        audit["equity_candidates_excluded_beyond_limit"] = [
            {"symbol": row["symbol"], "ins_code": row["ins_code"],
             "trades": row["_trades"], "traded_value": row["_value"]}
            for _, row in excluded_equity.iterrows()
        ]
        selected_codes = set(selected_equity["ins_code"].astype(str))
        retained = unique_output[
            (unique_output["fund_category"] != "equity")
            | unique_output["ins_code"].astype(str).isin(selected_codes)
        ].copy()
        result = retained.reset_index(drop=True)
        # Recount after deduplication so the audit always matches the final universe.
        audit["included_by_type"] = {
            category: int((result["fund_category"] == category).sum())
            for category in ("equity", "leveraged", "saffron")
        }
    else:
        result = pd.DataFrame(columns=[
            "symbol", "ins_code", "name", "fund_name", "fund_type_code",
            "fund_category", "registration_number", "fund_source",
        ])

    audit["included_count"] = int(len(result))
    audit["unmatched_count"] = int(len(audit["unmatched_records"]))
    audit["status"] = (
        "available" if len(result) and not audit["errors"] else
        "partial" if len(result) else
        "unavailable" if audit["errors"] else
        "no_matching_target_funds"
    )
    return result, audit
