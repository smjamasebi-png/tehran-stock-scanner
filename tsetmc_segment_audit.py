"""Conservative TSETMC segment, trade, and post-session notice audit.

The endpoint is undocumented. This script reports evidence and mismatches; it
never treats a zero canceled flag as proof that no later supervisory annulment
occurred. Block/numbered symbols are audited independently and never merged
into the ordinary symbol.
"""
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests
from data.trade_history import reconcile_trade_history

BASE = "https://cdn.tsetmc.com/api"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TARGETS = {"خودرو", "خودرو2", "خودرو3", "خودرو4", "شستا", "شستا2", "شستا3", "شستا4"}
AUDIT_DATE = os.getenv("AUDIT_DATE", "20261129")
OUT = Path("tsetmc_segment_audit.json")
CANCEL_WORDS = ("ابطال", "عدم تایید", "عدم تأیید", "تایید نشدن", "تأیید نشدن")


def get(path):
    response = requests.get(f"{BASE}/{path}", headers=HEADERS, timeout=(5, 12))
    response.raise_for_status()
    return response.json()


def rows_from(payload, key):
    value = payload.get(key, []) if isinstance(payload, dict) else []
    return value if isinstance(value, list) else []


def segment_info(symbol, identity=None):
    match = re.fullmatch(r"(.+?)([234])", symbol)
    suffix = match.group(2) if match else None
    canonical = match.group(1) if match else symbol
    code = str((identity or {}).get("cgrValCot", "")).strip()
    title = str((identity or {}).get("cgrValCotTitle", "")).strip()
    # Board classification must come from exchange metadata, never ticker suffix.
    if "بلوکی" in title or "بلوک" in title:
        board = "block"
    elif "خرده فروشی" in title or "خرده‌فروشی" in title or code == "O1":
        board = "retail"
    elif title and title not in {"-", "-'"}:
        board = "named_board"
    else:
        board = "unresolved"
    return {
        "canonical_symbol": canonical,
        "suffix": suffix,
        "segment": board,
        "board_code": code or None,
        "board_title": title or None,
        "suffix_is_not_board_evidence": True,
    }


def supervision_summary(payload):
    if isinstance(payload, dict):
        for key in ("supervision", "supervisionByInsCode", "supervisionList"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
        return [payload] if payload else []
    return payload if isinstance(payload, list) else []


def audit_supervision(ins_code, shared_lists):
    result = {"by_instrument": [], "source_lists": [], "errors": []}
    try:
        payload = get(f"Supervision/GetSupervisionByInsCode/{ins_code}")
        result["by_instrument"] = supervision_summary(payload)
    except Exception as exc:
        result["errors"].append({"endpoint": "by_instrument", "error": repr(exc)})
    # Reuse one market-wide snapshot; these lists are bounded/selected and
    # their absence must not be interpreted as proof of no annulment.
    for entry in shared_lists:
        list_type, rows, error = entry
        if error:
            result["errors"].append({"endpoint": f"source_list_{list_type}", "error": error})
            continue
        matched = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            row_code = str(row.get("insCode", ""))
            instrument = row.get("instrument") if isinstance(row.get("instrument"), dict) else {}
            if row_code == str(ins_code) or str(instrument.get("insCode", "")) == str(ins_code):
                matched.append(row)
        result["source_lists"].append({
            "type": list_type, "rows_scanned": len(rows), "matches": matched,
            "scope": "selected_supervision_list_not_complete_history"
        })
    records = result["by_instrument"]
    usable = []
    for wrapper in records:
        record = wrapper.get("supervision", wrapper) if isinstance(wrapper, dict) else {}
        if not isinstance(record, dict):
            continue
        meaningful = any([
            record.get("insCode"), record.get("instrumentID"),
            record.get("underSupervision") not in (None, 0, "0"),
            bool(record.get("reasons")), bool(record.get("additionalInfo")),
            bool(record.get("underSupervisionTitle"))
        ])
        if meaningful:
            usable.append(record)
    result["usable_by_instrument_records"] = usable
    result["evidence_status"] = (
        "record_found" if usable or any(x.get("matches") for x in result["source_lists"])
        else "inconclusive_no_usable_record"
    )
    return result


def volume_sum(rows):
    total = 0.0
    missing = 0
    for row in rows:
        try:
            total += float(row.get("qTitTran"))
        except (TypeError, ValueError):
            missing += 1
    return {"rows": len(rows), "volume_sum": total, "missing_volume_rows": missing}


def message_summary(payload):
    messages = rows_from(payload, "msg")
    selected = []
    for msg in messages:
        title = str(msg.get("tseTitle", ""))
        desc = str(msg.get("tseDesc", ""))
        combined = title + " " + desc
        if any(word in combined for word in CANCEL_WORDS):
            selected.append({"date": msg.get("dEven"), "time": msg.get("hEven"),
                             "title": title, "description": desc[:2000]})
    return {"message_count": len(messages), "cancellation_related": selected}


def gregorian_to_jalali(gy, gm, gd):
    """Convert Gregorian date parts to the Solar Hijri date used by MsgTop search."""
    g_days_in_month = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100
        + (gy2 + 399) // 400 + gd + g_days_in_month[gm - 1]
    )
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


def daily_cancellation_message_audit():
    """Search the audit date for cancellation/non-approval phrases, then map symbols."""
    try:
        gy, gm, gd = int(AUDIT_DATE[:4]), int(AUDIT_DATE[4:6]), int(AUDIT_DATE[6:8])
        jy, jm, jd = gregorian_to_jalali(gy, gm, gd)
        shamsi_date = f"{jy:04d}-{jm:02d}-{jd:02d}"
    except Exception as exc:
        return {
            "audit_date_gregorian": AUDIT_DATE,
            "error": f"date_conversion_failed: {exc!r}",
            "evidence_status": "inconclusive_date_conversion_failed",
        }

    # The second path parameter is a text-search term, not a ticker symbol.
    terms = (
        "ابطال",
        "عدم تایید",
        "عدم تأیید",
        "عدم تاييد",
        "عدم تایید بخشی",
        "عدم تأیید بخشی",
        "تأیید نشدن",
        "تایید نشدن",
    )
    symbols = sorted(TARGETS, key=len, reverse=True)
    found = {}
    term_results = []
    errors = []

    for term in terms:
        try:
            payload = get(
                f"Msg/GetMsgByDevenAndLVal18AFC/{shamsi_date}/{quote(term, safe='')}"
            )
            messages = rows_from(payload, "msg")
            term_results.append({"term": term, "message_count": len(messages)})
            for msg in messages:
                title = str(msg.get("tseTitle", ""))
                desc = str(msg.get("tseDesc", ""))
                combined = title + " " + desc
                key = (
                    str(msg.get("dEven", "")),
                    str(msg.get("hEven", "")),
                    title,
                    desc,
                )
                if key not in found:
                    mentioned = [symbol for symbol in symbols if symbol in combined]
                    found[key] = {
                        "date": msg.get("dEven"),
                        "time": msg.get("hEven"),
                        "title": title,
                        "description": desc[:3000],
                        "matched_search_terms": [term],
                        "mentioned_target_symbols": mentioned,
                    }
                elif term not in found[key]["matched_search_terms"]:
                    found[key]["matched_search_terms"].append(term)
        except Exception as exc:
            errors.append({"term": term, "error": repr(exc)})

    messages = list(found.values())
    target_matches = {
        symbol: [msg for msg in messages if symbol in msg["mentioned_target_symbols"]]
        for symbol in sorted(TARGETS)
    }
    return {
        "audit_date_gregorian": AUDIT_DATE,
        "query_date_solar_hijri": shamsi_date,
        "search_terms": list(terms),
        "term_results": term_results,
        "query_errors": errors,
        "unique_message_count": len(messages),
        "cancellation_related_messages": messages,
        "target_matches": target_matches,
        "scope": "date_specific_message_text_search_by_cancellation_terms",
        "absence_is_not_proof_of_no_annulment": True,
        "evidence_status": (
            "messages_found" if messages else
            "no_matching_messages_in_successful_queries" if term_results else
            "inconclusive_all_queries_failed"
        ),
    }


def marketwide_cancellation_messages(payload):
    """Inspect the market-wide supervisor feed for post-session non-approval notices."""
    messages = rows_from(payload, "msg")
    selected = []
    symbols = sorted(TARGETS, key=len, reverse=True)
    for msg in messages:
        date = str(msg.get("dEven", ""))
        if date and date != AUDIT_DATE:
            continue
        title = str(msg.get("tseTitle", ""))
        desc = str(msg.get("tseDesc", ""))
        combined = title + " " + desc
        if not any(word in combined for word in CANCEL_WORDS):
            continue
        mentioned = [symbol for symbol in symbols if symbol in combined]
        selected.append({
            "date": msg.get("dEven"),
            "time": msg.get("hEven"),
            "title": title,
            "description": desc[:3000],
            "mentioned_target_symbols": mentioned,
        })
    return {
        "feed_message_count": len(messages),
        "audit_date": AUDIT_DATE,
        "cancellation_related_messages": selected,
        "scope": "latest_500_marketwide_flow_messages_bounded_by_endpoint_top_parameter",
        "absence_is_not_proof_of_no_annulment": True,
    }



def load_identity(ins_code):
    payload = get(f"Instrument/GetInstrumentIdentity/{ins_code}")
    identity = payload.get("instrumentIdentity", payload)
    return identity if isinstance(identity, dict) else {}


def discover_missing_related_symbols(selected_rows):
    """Use TSETMC search + identity metadata to discover numbered related instruments.

    Search results expose insCode/insCode2/insCode3/insCode4, but those fields
    are only candidate IDs. A candidate is accepted only when its own identity
    confirms an exact lVal18AFC match to one of TARGETS.
    """
    found = {}
    audit = {"searches": [], "identity_checks": [], "discovered": [], "errors": []}
    missing = TARGETS - set(selected_rows)
    roots = sorted({re.sub(r"[234]$", "", symbol) for symbol in missing})
    for root in roots:
        try:
            payload = get(f"Instrument/GetInstrumentSearch/{quote(root, safe='')}")
            results = rows_from(payload, "instrumentSearch")
            exact_root_results = [
                result for result in results
                if isinstance(result, dict)
                and str(result.get("lVal18AFC") or "").strip() == root
            ]
            audit["searches"].append({
                "query": root,
                "result_count": len(results),
                "exact_symbol_rows": len(exact_root_results),
            })
        except Exception as exc:
            audit["errors"].append({"query": root, "error": repr(exc)})
            continue

        # Search is substring-oriented and may return many unrelated issuers.
        # Only the exact base-symbol row can provide the four related segment IDs.
        candidate_codes = []
        selected_codes = {
            str(row.get("insCode") or "").strip()
            for row in selected_rows.values()
            if isinstance(row, dict)
        }
        for result in exact_root_results:
            for key in ("insCode", "insCode2", "insCode3", "insCode4"):
                code = str(result.get(key) or "").strip()
                if code and code not in candidate_codes and code not in selected_codes:
                    candidate_codes.append(code)

        print(json.dumps({
            "discovery_query": root,
            "search_results": len(results),
            "exact_symbol_rows": len(exact_root_results),
            "identity_checks_required": len(candidate_codes),
        }, ensure_ascii=False), flush=True)

        for code in candidate_codes:
            try:
                identity = load_identity(code)
                symbol = str(identity.get("lVal18AFC") or "").strip()
                audit["identity_checks"].append({
                    "query": root, "requested_ins_code": code,
                    "identity_symbol": symbol or None,
                    "board_code": identity.get("cgrValCot"),
                    "board_title": identity.get("cgrValCotTitle"),
                })
                if symbol in TARGETS and symbol not in selected_rows and symbol not in found:
                    found[symbol] = {
                        "lva": symbol,
                        "insCode": code,
                        "cgrValCot": identity.get("cgrValCot"),
                        "flow": identity.get("flow"),
                    }
                    audit["discovered"].append({
                        "symbol": symbol, "ins_code": code,
                        "board_code": identity.get("cgrValCot"),
                        "board_title": identity.get("cgrValCotTitle"),
                    })
            except Exception as exc:
                audit["errors"].append({
                    "query": root, "candidate_ins_code": code,
                    "error": repr(exc),
                })
    return found, audit


def main():
    report = {
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "audit_date": AUDIT_DATE,
        "policy": {
            "numbered_segments_are_not_merged": True,
            "zero_canceled_flag_is_not_proof_of_no_later_annulment": True,
            "final_annulment_confirmation_requires_post_session_supervisory_evidence": True,
        },
        "targets": [],
        "errors": [],
    }

    # Keep issuer-segment discovery independent from the trade/supervision audit.
    # This prevents a slow identity lookup from blocking the base-symbol audit.
    mode = os.getenv("AUDIT_MODE", "audit").strip().lower()
    market_rows = rows_from(get("ClosingPrice/GetMarketWatch"), "marketwatch")
    selected_rows = {
        str(row.get("lva", "")).strip(): row
        for row in market_rows
        if str(row.get("lva", "")).strip() in TARGETS
    }

    if mode == "discovery":
        discovered_rows, discovery_audit = discover_missing_related_symbols(selected_rows)
        discovery_report = {
            "audit_date": AUDIT_DATE,
            "mode": "discovery",
            "selected_marketwatch_symbols": sorted(selected_rows),
            "discovered_related_symbols": discovered_rows,
            "missing_symbols_after_discovery": sorted(TARGETS - set(selected_rows) - set(discovered_rows)),
            "related_symbol_discovery": discovery_audit,
            "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        Path("tsetmc_related_symbol_discovery.json").write_text(
            json.dumps(discovery_report, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        print(json.dumps({
            "mode": "discovery",
            "selected": sorted(selected_rows),
            "discovered": sorted(discovered_rows),
            "missing": discovery_report["missing_symbols_after_discovery"],
            "identity_checks": len(discovery_audit.get("identity_checks", [])),
            "errors": len(discovery_audit.get("errors", [])),
        }, ensure_ascii=False), flush=True)
        return

    # Merge the last independently verified discovery output. Discovery stays
    # a separate job; the trade audit consumes its persisted instrument IDs.
    discovery_path = Path("data/tsetmc_related_symbol_discovery.json")
    discovery_meta = {"status": "discovery_report_unavailable"}
    if discovery_path.exists():
        try:
            discovery_data = json.loads(discovery_path.read_text(encoding="utf-8"))
            discovered = discovery_data.get("discovered_related_symbols", {})
            merged_symbols = []
            for symbol, row in discovered.items():
                if symbol in TARGETS and isinstance(row, dict) and row.get("insCode"):
                    selected_rows.setdefault(symbol, row)
                    merged_symbols.append(symbol)
            discovery_meta = {
                "status": "loaded",
                "source_audit_date": discovery_data.get("audit_date"),
                "source_run_id": discovery_data.get("source_run_id"),
                "marketwatch_selected_symbols": sorted(discovery_data.get("selected_marketwatch_symbols", [])),
                "discovered_symbols_merged": sorted(merged_symbols),
                "discovery_missing_symbols": discovery_data.get("missing_symbols_after_discovery", []),
            }
        except Exception as exc:
            discovery_meta = {"status": "discovery_report_invalid", "error": repr(exc)}
    discovery_meta["audit_symbols"] = sorted(selected_rows)
    discovery_meta["missing_symbols_before_audit"] = sorted(TARGETS - set(selected_rows))
    report["related_symbol_discovery"] = discovery_meta

    # Market-wide supervisor feed: post-session partial non-approval notices
    # are often published as market messages rather than only on each symbol page.
    try:
        marketwide_payload = get("Msg/GetMsgByFlow/0/500")
        report["marketwide_cancellation_notice_audit"] = marketwide_cancellation_messages(marketwide_payload)
    except Exception as exc:
        report["marketwide_cancellation_notice_audit"] = {
            "error": repr(exc),
            "evidence_status": "inconclusive_feed_unavailable",
        }

    # Search the audit date for cancellation/non-approval messages. The API's
    # second parameter is a message-text term, and its date is Solar Hijri.
    report["daily_cancellation_message_audit"] = daily_cancellation_message_audit()

    # Fetch each selected supervision list once, not once per symbol.
    shared_supervision_lists = []
    for list_type in (1, 2, 3):
        try:
            payload = get(f"Supervision/GetSupervisionListBySourceID/1/{list_type}")
            shared_supervision_lists.append((list_type, supervision_summary(payload), None))
        except Exception as exc:
            shared_supervision_lists.append((list_type, [], repr(exc)))

    for symbol in sorted(selected_rows):
        row = selected_rows[symbol]
        code = str(row.get("insCode", ""))
        item = {
            "symbol": symbol,
            "ins_code": code,
            "segment": segment_info(symbol),
            "marketwatch_fields": {k: row.get(k) for k in (
                "lva", "l30", "insCode", "cgrValCot", "cs", "flow",
                "pDrCotVal", "pcl", "qtj", "qtc", "vc"
            )},
        }

        # Identity/board metadata: useful to distinguish similarly named instruments.
        try:
            identity = load_identity(code)
            item["identity_summary"] = {
                k: identity.get(k) for k in (
                    "insCode", "lVal18AFC", "lVal30", "cgrValCot",
                    "cgrValCotTitle", "flow", "flowTitle", "cs", "cSoc30"
                ) if isinstance(identity, dict) and k in identity
            }
            item["identity_loaded"] = bool(identity)
            item["segment"] = segment_info(symbol, identity if isinstance(identity, dict) else {})
        except Exception as exc:
            item["identity_error"] = repr(exc)
            item["segment"] = segment_info(symbol, {})

        # Daily final snapshot for the selected date.
        daily_row = None
        try:
            daily_payload = get(f"ClosingPrice/GetClosingPriceDailyList/{code}/0")
            daily_rows = rows_from(daily_payload, "closingPriceDaily")
            matching = [x for x in daily_rows if str(x.get("dEven")) == AUDIT_DATE]
            daily_row = matching[-1] if matching else None
            item["daily_audit_row"] = daily_row
            item["daily_trade_count"] = (daily_row or {}).get("zTotTran")
        except Exception as exc:
            item["daily_error"] = repr(exc)

        # Compare summarized and detailed modes. The detailed false mode is the
        # source used for per-trade cancellation flags and exact de-duplication.
        mode_results = {}
        for mode in ("true", "false"):
            try:
                payload = get(f"Trade/GetTradeHistory/{code}/{AUDIT_DATE}/{mode}")
                trades = rows_from(payload, "tradeHistory")
                mode_results[mode] = volume_sum(trades)
                if mode == "false":
                    detailed_rows = trades
            except Exception as exc:
                mode_results[mode] = {"error": repr(exc)}
                if mode == "false":
                    detailed_rows = []

        item["trade_history_modes"] = mode_results
        try:
            daily_volume = (daily_row or {}).get("qTotTran5J")
            audit = reconcile_trade_history(detailed_rows, daily_volume=daily_volume)
            item["trade_audit"] = {
                "raw_rows": audit["raw_row_count"],
                "unique_rows": audit["unique_row_count"],
                "exact_duplicates": audit["exact_duplicate_rows"],
                "exact_duplicate_volume": audit["exact_duplicate_volume"],
                "status_counts": audit["status_row_counts"],
                "status_volume_sums": audit["status_volume_sums"],
                "missing_volume_rows": audit["missing_volume_rows"],
                "status_complete": audit["status_complete"],
                "no_trade_day": bool(daily_row and float(daily_row.get("zTotTran") or 0) == 0),
                "daily_volume": audit["daily_volume"],
                "valid_volume_matches_daily": audit["valid_volume_matches_daily"],
                "valid_volume_minus_daily": audit["valid_volume_minus_daily"],
                "canceled_field_values": dict(Counter(
                    str(x.get("canceled")) for x in detailed_rows
                )),
                "row_fields": sorted({
                    k for x in detailed_rows if isinstance(x, dict) for k in x
                }),
                "sample_rows": detailed_rows[:2],
            }
        except Exception as exc:
            item["trade_audit_error"] = repr(exc)

        # Explicit supervision state/reason endpoints complement supervisor messages.
        item["supervision_audit"] = audit_supervision(code, shared_supervision_lists)

        # Symbol-specific notices can disclose partial/non-approval of trades.
        try:
            notice_payload = get(f"Msg/GetMsgByInsCode/{code}")
            item["issuer_notice_audit"] = message_summary(notice_payload)
        except Exception as exc:
            item["issuer_notice_error"] = repr(exc)

        report["targets"].append(item)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(json.dumps({
            "symbol": symbol,
            "segment": item["segment"],
            "identity": item.get("identity_summary"),
            "supervision": item.get("supervision_audit"),
            "trade_audit": item.get("trade_audit", item.get("trade_audit_error")),
            "trade_history_modes": mode_results,
            "issuer_notices": item.get("issuer_notice_audit", item.get("issuer_notice_error")),
        }, ensure_ascii=False, default=str), flush=True)

    found = {x["symbol"] for x in report["targets"]}
    report["missing_symbols"] = sorted(TARGETS - found)
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    report["overall_assessment"] = (
        "annulment_evidence_inconclusive_requires_post_session_validation"
        if report["targets"] else "no_target_data_received"
    )
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({
        "found": sorted(found),
        "missing": report["missing_symbols"],
        "assessment": report["overall_assessment"],
    }, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
