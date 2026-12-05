from data.market_data import get_market_watch, get_daily_history, get_trade_history
from data.trade_history import reconcile_trade_history, prepare_valid_trade_history
from data.data_quality import check_history, prepare_history
from data.indicators import calculate_indicators

import numpy as np
import pandas as pd
import requests
import time
from unittest.mock import patch, Mock


def test_trade_history_transient_retry():
    """A transient CDN 502 should be retried and then parsed successfully."""
    class FakeResponse:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(
                    f"HTTP {self.status_code}", response=self
                )

        def json(self):
            return self._payload

    fake_session = type("FakeSession", (), {})()
    fake_session.get = Mock(side_effect=[
        FakeResponse(502),
        FakeResponse(200, {"tradeHistory": [{"nTran": 1}]})
    ])
    with patch(
        "data.market_data._get_http_session",
        return_value=fake_session,
    ), patch("data.market_data.time.sleep") as mocked_sleep:
        rows = get_trade_history("12345", "20261129", mode="false")

    if fake_session.get.call_count != 2:
        raise AssertionError("Transient 502 response was not retried exactly once.")
    if rows != [{"nTran": 1}]:
        raise AssertionError(f"Unexpected trade-history retry result: {rows!r}")
    if not mocked_sleep.called:
        raise AssertionError("Retry backoff was not applied.")
    print("Trade-history transient HTTP retry: PASSED")


def test_data_quality_audit():
    """Exercise quality checks against deliberately flawed raw rows."""

    sample = pd.DataFrame({
        "date": [20260101, 20260102, 20260102, 0, 20260105],
        "close": [100, 101, 102, 103, 0],
        "last": [100, 101, 102, 103, 0],
        "high": [102, 103, 104, 105, 0],
        "low": [98, 99, 100, 101, 0],
        "volume": [1000, 0, 1200, 500, -1]
    })

    report = check_history(sample)
    expected = {
        "invalid_dates": 1,
        "duplicate_dates": 1,
        "zero_volume_records": 1,
        "negative_volume_records": 1,
        "invalid_prices": 1
    }
    for key, value in expected.items():
        if report[key] != value:
            raise AssertionError(
                f"Data quality count mismatch for {key}: "
                f"{report[key]} != {value}"
            )
    if report["valid"]:
        raise AssertionError("Flawed synthetic history was incorrectly marked valid.")

    clean = sample.iloc[[0]].copy()
    clean_report = check_history(clean)
    if not clean_report["valid"]:
        raise AssertionError(
            "Clean synthetic history was incorrectly marked invalid: "
            + str(clean_report["warnings"])
        )

    print("Raw history data-quality audit: PASSED")


def test_ichimoku_no_lookahead():
    """Verify current cloud values use only data available on the same date."""

    count = 100
    index = np.arange(count, dtype=float)

    close = 100 + index * 0.35 + np.sin(index / 4) * 3
    high = close + 2 + (index % 3) * 0.2
    low = close - 2 - (index % 4) * 0.15
    volume = 100000 + index * 1000

    synthetic = pd.DataFrame({
        "close": close,
        "high": high,
        "low": low,
        "volume": volume
    })

    test_index = 80
    original_result = calculate_indicators(synthetic)

    required_clouds = [
        "ICHIMOKU_CLOUD_A_NOW",
        "ICHIMOKU_CLOUD_B_NOW"
    ]

    missing_clouds = [
        col for col in required_clouds
        if col not in original_result.columns
    ]
    if missing_clouds:
        raise AssertionError(
            "Missing Ichimoku cloud columns: " + ", ".join(missing_clouds)
        )

    tenkan_manual = (
        synthetic["high"].iloc[test_index - 8:test_index + 1].max()
        + synthetic["low"].iloc[test_index - 8:test_index + 1].min()
    ) / 2

    kijun_manual = (
        synthetic["high"].iloc[test_index - 25:test_index + 1].max()
        + synthetic["low"].iloc[test_index - 25:test_index + 1].min()
    ) / 2

    cloud_a_manual = (tenkan_manual + kijun_manual) / 2

    cloud_b_manual = (
        synthetic["high"].iloc[test_index - 51:test_index + 1].max()
        + synthetic["low"].iloc[test_index - 51:test_index + 1].min()
    ) / 2

    actual_a = original_result.loc[test_index, "ICHIMOKU_CLOUD_A_NOW"]
    actual_b = original_result.loc[test_index, "ICHIMOKU_CLOUD_B_NOW"]

    if not np.isclose(actual_a, cloud_a_manual, rtol=1e-10, atol=1e-10):
        raise AssertionError(
            f"Cloud A manual calculation mismatch: {actual_a} != {cloud_a_manual}"
        )

    if not np.isclose(actual_b, cloud_b_manual, rtol=1e-10, atol=1e-10):
        raise AssertionError(
            f"Cloud B manual calculation mismatch: {actual_b} != {cloud_b_manual}"
        )

    changed_future = synthetic.copy()
    future_index = np.arange(test_index + 1, count, dtype=float)
    changed_future.loc[test_index + 1:, "close"] += 500 + future_index
    changed_future.loc[test_index + 1:, "high"] += 700 + future_index
    changed_future.loc[test_index + 1:, "low"] += 300 + future_index
    changed_future.loc[test_index + 1:, "volume"] *= 10

    changed_result = calculate_indicators(changed_future)

    for col in required_clouds:
        before = original_result.loc[test_index, col]
        after = changed_result.loc[test_index, col]
        if not np.isclose(before, after, rtol=1e-10, atol=1e-10):
            raise AssertionError(
                f"Future data changed {col} at index {test_index}: "
                f"{before} -> {after}"
            )

    print("Ichimoku manual calculation: PASSED")
    print("Ichimoku future-data leakage check: PASSED")
    print("Cloud A NOW:", actual_a)
    print("Cloud B NOW:", actual_b)



def test_trade_history_reconciliation():
    """Verify exact-copy removal, canceled exclusion, and unknown quarantine."""
    first = {
        "nTran": 5, "hEven": 90000, "pTran": 100,
        "qTitTran": 100, "canceled": 0
    }
    rows = [
        first,
        dict(first),
        {
            "nTran": 5, "hEven": 90100, "pTran": 100,
            "qTitTran": 50, "canceled": 0
        },
        {
            "nTran": 6, "hEven": 90200, "pTran": 100,
            "qTitTran": 10, "canceled": 1
        },
        {
            "nTran": 7, "hEven": 90300, "pTran": 100,
            "qTitTran": 7
        },
    ]

    report = reconcile_trade_history(rows, daily_volume=150)
    expected = {
        "raw_row_count": 5,
        "unique_row_count": 4,
        "exact_duplicate_rows": 1,
        "status_row_counts": {"valid": 2, "canceled": 1, "unknown": 1},
        "valid_volume": 150.0,
        "canceled_volume": 10.0,
        "unknown_volume": 7.0,
        "status_complete": False,
        "valid_volume_matches_daily": False,
    }
    for key, value in expected.items():
        if report[key] != value:
            raise AssertionError(
                f"Trade-history reconciliation mismatch for {key}: "
                f"{report[key]!r} != {value!r}"
            )

    clean_rows = prepare_valid_trade_history(rows)
    if len(clean_rows) != 2:
        raise AssertionError("Only explicitly valid, deduplicated rows should remain.")
    if set(clean_rows["hEven"].tolist()) != {90000, 90100}:
        raise AssertionError("Different timestamps sharing nTran were incorrectly merged.")

    no_unknown = reconcile_trade_history(rows[:4], daily_volume=150)
    if not no_unknown["status_complete"] or not no_unknown["valid_volume_matches_daily"]:
        raise AssertionError("Complete valid trades should reconcile to daily volume.")

    print("Trade-history exact deduplication: PASSED")
    print("Trade-history canceled exclusion: PASSED")
    print("Trade-history unknown-status quarantine: PASSED")
    print("Trade-history daily-volume reconciliation: PASSED")

print("===== ADVANCED TECHNICAL INDICATORS TEST =====")

market = get_market_watch()

matches = market[
    market["symbol"].astype(str).str.strip() == "خودرو"
]

if matches.empty:
    raise ValueError("Symbol خودرو was not found in market watch.")

row = matches.iloc[0]

print("Symbol:", row["symbol"])
print("Code:", row["ins_code"])

def _tsetmc_get_json_with_retries(url, retries=3):
    """Fetch TSETMC JSON with bounded backoff for transient CDN failures."""
    transient_statuses = {429, 500, 502, 503, 504}
    for attempt in range(retries + 1):
        try:
            response = requests.get(
                url,
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
                timeout=(8, 20),
            )
            if response.status_code in transient_statuses and attempt < retries:
                time.sleep(0.5 * (2 ** attempt))
                continue
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status not in transient_statuses or attempt >= retries:
                raise
            time.sleep(0.5 * (2 ** attempt))
    raise requests.RequestException("TSETMC request failed after retries")


# Discover related TSETMC instruments (including any separately listed
# block-trading instrument) before attempting a block-volume comparison.
print("\\n===== BLOCK TRADE RELATED-INSTRUMENT DISCOVERY =====")
related_search_status = "UNAVAILABLE"
related_instruments = []
related_search_url = (
    "https://cdn.tsetmc.com/api/Instrument/GetInstrumentSearch/"
    + requests.utils.quote("خودرو")
)
try:
    related_response = requests.get(
        related_search_url,
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
        timeout=(8, 20),
    )
    related_response.raise_for_status()
    related_payload = related_response.json()
    related_instruments = related_payload.get("instrumentSearch", [])
    related_search_status = "OK"
except Exception as exc:
    print("Related instrument search failed:", repr(exc))

for related_item in related_instruments:
    name = str(related_item.get("lVal30") or "")
    symbol = str(related_item.get("lVal18AFC") or "")
    if "خودرو" in name or "خودرو" in symbol:
        print("related_instrument_candidate:", {
            "symbol": symbol,
            "name": name,
            "insCode": related_item.get("insCode"),
            "insCode2": related_item.get("insCode2"),
            "insCode3": related_item.get("insCode3"),
            "insCode4": related_item.get("insCode4"),
            "flow": related_item.get("flow"),
            "flowTitle": related_item.get("flowTitle"),
            "cgrValCot": related_item.get("cgrValCot"),
            "cgrValCotTitle": related_item.get("cgrValCotTitle"),
        })

print("block_trade_related_instrument_discovery:", {
    "status": related_search_status,
    "candidate_count": len(related_instruments),
    "response_fields": (
        sorted(related_instruments[0].keys()) if related_instruments else []
    ),
})

# Secondary/tertiary/quaternary codes may be historical aliases, not block
# instruments. Resolve each code independently and inspect whether it has
# identity metadata and recent daily records.
print("\\n===== RELATED INSCODE IDENTITY AND HISTORY AUDIT =====")
main_vehicle_match = next(
    (
        item for item in related_instruments
        if str(item.get("lVal18AFC") or "").strip() == "خودرو"
    ),
    None,
)
related_code_audit = []
if main_vehicle_match:
    related_codes = {
        "primary": main_vehicle_match.get("insCode"),
        "secondary": main_vehicle_match.get("insCode2"),
        "tertiary": main_vehicle_match.get("insCode3"),
        "quaternary": main_vehicle_match.get("insCode4"),
    }
    for code_role, code_value in related_codes.items():
        code_value = str(code_value or "").strip()
        if not code_value:
            continue
        audit_item = {
            "role": code_role,
            "insCode": code_value,
            "identity_status": "UNAVAILABLE",
            "daily_status": "UNAVAILABLE",
        }
        try:
            identity_payload = _tsetmc_get_json_with_retries(
                f"https://cdn.tsetmc.com/api/Instrument/GetInstrumentIdentity/{code_value}"
            )
            identity_data = identity_payload.get("instrumentIdentity", {})
            audit_item["identity_status"] = "OK"
            audit_item["identity_fields"] = sorted(identity_data.keys()) if isinstance(identity_data, dict) else []
            audit_item["identity_sample"] = identity_data if isinstance(identity_data, dict) else str(identity_data)[:500]
        except Exception as exc:
            audit_item["identity_error"] = repr(exc)
        try:
            daily_payload = _tsetmc_get_json_with_retries(
                f"https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/{code_value}/0"
            )
            daily_rows = daily_payload.get("closingPriceDaily", [])
            audit_item["daily_status"] = "OK"
            audit_item["daily_row_count"] = len(daily_rows)
            audit_item["daily_latest_dates"] = [
                str(item.get("dEven")) for item in daily_rows[:5]
            ]
            # Retain ten recent sessions so the BK/B1 candidate can be
            # evaluated across both active and inactive dates.
            audit_item["daily_latest_samples"] = [
                {
                    "dEven": item.get("dEven"),
                    "pClosing": item.get("pClosing"),
                    "qTotTran5J": item.get("qTotTran5J"),
                    "qTotCap": item.get("qTotCap"),
                    "zTotTran": item.get("zTotTran"),
                }
                for item in daily_rows[:10]
            ]
        except Exception as exc:
            audit_item["daily_error"] = repr(exc)
        related_code_audit.append(audit_item)
        print("related_inscode_audit:", audit_item)
else:
    print("Exact خودرو search result was not found; secondary-code audit skipped.")

print("related_inscode_audit_summary:", {
    "codes_tested": len(related_code_audit),
    "identity_available": sum(x.get("identity_status") == "OK" for x in related_code_audit),
    "daily_history_available": sum(x.get("daily_status") == "OK" for x in related_code_audit),
    "note": "Secondary codes are not assumed to be block-trading instruments.",
})

# Compare the same recent trading dates across the primary instrument and all
# related instrument codes. Identity/market-segment metadata is reported as
# evidence; no related code is labeled "block" solely because of its suffix.
print("\\n===== RELATED INSTRUMENT TRADE-HISTORY RECONCILIATION =====")
primary_audit_item = next(
    (item for item in related_code_audit if item.get("role") == "primary"),
    None,
)
comparison_dates = [
    str(item.get("dEven"))
    for item in (primary_audit_item or {}).get("daily_latest_samples", [])[:10]
    if item.get("dEven") is not None
]
def _related_audit_number(value):
    """Local numeric parser; this audit block runs before the later helpers."""
    try:
        number = float(value)
        return number if np.isfinite(number) else None
    except (TypeError, ValueError):
        return None


related_trade_audit = []
for code_item in related_code_audit:
    identity = code_item.get("identity_sample")
    if not isinstance(identity, dict):
        identity = {}
    daily_by_date = {
        str(item.get("dEven")): item
        for item in code_item.get("daily_latest_samples", [])
        if item.get("dEven") is not None
    }
    for audit_date in comparison_dates:
        daily_item = daily_by_date.get(audit_date)
        result_item = {
            "role": code_item.get("role"),
            "insCode": code_item.get("insCode"),
            "symbol": identity.get("lVal18AFC"),
            "instrumentID": identity.get("instrumentID"),
            "cIsin": identity.get("cIsin"),
            "yMarNSC": identity.get("yMarNSC"),
            "cgrValCot": identity.get("cgrValCot"),
            "cgrValCotTitle": identity.get("cgrValCotTitle"),
            "flow": identity.get("flow"),
            "date": audit_date,
            "daily_volume": (
                _related_audit_number(daily_item.get("qTotTran5J"))
                if daily_item else None
            ),
            "daily_value": (
                _related_audit_number(daily_item.get("qTotCap"))
                if daily_item else None
            ),
            "daily_trade_count": (
                _related_audit_number(daily_item.get("zTotTran"))
                if daily_item else None
            ),
            "trade_history_status": "NO_DAILY_ROW" if daily_item is None else "UNAVAILABLE",
        }
        if daily_item is not None:
            try:
                related_rows = get_trade_history(
                    code_item["insCode"], audit_date, mode="false"
                )
                related_reconciliation = reconcile_trade_history(
                    related_rows,
                    daily_volume=result_item["daily_volume"],
                )
                result_item.update({
                    "trade_history_status": "OK",
                    "raw_trade_rows": related_reconciliation["raw_row_count"],
                    "unique_trade_rows": related_reconciliation["unique_row_count"],
                    "valid_trade_rows": related_reconciliation["status_row_counts"]["valid"],
                    "canceled_trade_rows": related_reconciliation["status_row_counts"]["canceled"],
                    "unknown_trade_rows": related_reconciliation["status_row_counts"]["unknown"],
                    "valid_trade_volume": related_reconciliation["valid_volume"],
                    "canceled_trade_volume": related_reconciliation["canceled_volume"],
                    "unknown_trade_volume": related_reconciliation["unknown_volume"],
                    "valid_volume_matches_daily": related_reconciliation["valid_volume_matches_daily"],
                    "status_complete": related_reconciliation["status_complete"],
                })
            except (requests.RequestException, ValueError, TypeError) as exc:
                result_item["trade_history_error"] = repr(exc)
        related_trade_audit.append(result_item)
        print("related_instrument_trade_history_audit:", result_item)
        time.sleep(0.12)

print("related_instrument_trade_history_audit_summary:", {
    "related_codes": len(related_code_audit),
    "comparison_dates": comparison_dates,
    "checks": len(related_trade_audit),
    "history_available": sum(x.get("trade_history_status") == "OK" for x in related_trade_audit),
    "reconciled": sum(x.get("valid_volume_matches_daily") is True for x in related_trade_audit),
    "unreconciled": sum(
        x.get("trade_history_status") == "OK"
        and x.get("valid_volume_matches_daily") is False
        for x in related_trade_audit
    ),
    "unavailable": sum(x.get("trade_history_status") != "OK" for x in related_trade_audit),
    "classification_note": (
        "Market segment and identity fields are evidence only; a related code "
        "is not classified as block trading without corroborating TSETMC metadata "
        "and volume/history behavior."
    ),
})

raw_history = get_daily_history(row["ins_code"], pause=0, preserve_invalid=True)

# Fetch the original API payload independently to inspect exact source fields.
api_url = (
    "https://cdn.tsetmc.com/api/ClosingPrice/"
    f"GetClosingPriceDailyList/{row['ins_code']}/0"
)
api_response = requests.get(
    api_url,
    headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
    timeout=30
)
api_response.raise_for_status()
api_rows = api_response.json().get("closingPriceDaily", [])
api_by_date = {
    str(item.get("dEven")): item
    for item in api_rows
}

# Fetch TSETMC's instrument-specific price-adjustment events.
# This is an independent diagnostic only; it never changes source prices.
adjust_url = (
    "https://cdn.tsetmc.com/api/ClosingPrice/"
    f"GetPriceAdjustList/{row['ins_code']}"
)
adjustment_rows = []
adjustment_status = "SKIPPED"
try:
    adjust_response = requests.get(
        adjust_url,
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
        timeout=(8, 20)
    )
    adjust_response.raise_for_status()
    adjustment_rows = adjust_response.json().get("priceAdjust", [])
    adjustment_status = "OK"
except (requests.RequestException, ValueError, TypeError) as exc:
    print("Price-adjustment history unavailable; comparison skipped:", repr(exc))

# Cross-check the CDN JSON against TSETMC's legacy InstTradeHistory CSV.
legacy_url = "http://old.tsetmc.com/tsev2/data/InstTradeHistory.aspx"
legacy_by_date = {}
legacy_status = "SKIPPED"
try:
    legacy_response = requests.get(
        legacy_url,
        params={"i": row["ins_code"], "Top": 999999, "A": 0},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=(8, 20),
    )
    legacy_response.raise_for_status()
    for line in legacy_response.text.strip().split(";"):
        if not line:
            continue
        fields = line.split("@")
        if len(fields) != 10:
            continue
        try:
            legacy_by_date[fields[0]] = {
                "date": fields[0],
                "high": float(fields[1]),
                "low": float(fields[2]),
                "close": float(fields[3]),
                "last": float(fields[4]),
                "open": float(fields[5]),
                "yesterday": float(fields[6]),
                "value": float(fields[7]),
                "volume": float(fields[8]),
                "trades": float(fields[9]),
            }
        except (TypeError, ValueError):
            continue
    legacy_status = "OK"
except requests.RequestException as exc:
    print("Legacy history unavailable; comparison skipped:", repr(exc))

audit_dates = ["20081207", "20110529", "20090620", "20261129"]

print("\n===== TSETMC CDN VS LEGACY HISTORY CROSS-CHECK =====")
print("legacy_records:", len(legacy_by_date))
for audit_date in audit_dates:
    cdn = api_by_date.get(audit_date)
    legacy = legacy_by_date.get(audit_date)
    print(f"comparison_{audit_date}:")
    if cdn is None or legacy is None:
        print({"cdn_found": cdn is not None, "legacy_found": legacy is not None})
        continue
    print({
        "cdn": {
            "close": cdn.get("pClosing"),
            "last": cdn.get("pDrCotVal"),
            "high": cdn.get("priceMax"),
            "low": cdn.get("priceMin"),
            "volume": cdn.get("qTotTran5J"),
        },
        "legacy": legacy,
        "match": {
            "close": float(cdn.get("pClosing") or 0) == legacy["close"],
            "last": float(cdn.get("pDrCotVal") or 0) == legacy["last"],
            "high": float(cdn.get("priceMax") or 0) == legacy["high"],
            "low": float(cdn.get("priceMin") or 0) == legacy["low"],
            "volume": float(cdn.get("qTotTran5J") or 0) == legacy["volume"],
        },
    })

print("\n===== ORIGINAL TSETMC API FIELD AUDIT =====")
print("api_records:", len(api_rows))
if api_rows:
    print("available_source_fields:", sorted(api_rows[0].keys()))
for audit_date in audit_dates:
    print(f"raw_api_record_{audit_date}:")
    print(api_by_date.get(audit_date, "DATE NOT FOUND IN API RESPONSE"))
quality_report = check_history(raw_history)
print("\n===== RAW HISTORY QUALITY REPORT =====")
for key, value in quality_report.items():
    print(f"{key}: {value}")

# Diagnostic-only inspection: preserve source rows and show overlapping flags.
diagnostic = raw_history.copy()
for col in ["date", "close", "last", "high", "low", "volume"]:
    diagnostic[col] = pd.to_numeric(diagnostic[col], errors="coerce")

bad_price = (
    diagnostic[["close", "last", "high", "low"]].isna().any(axis=1)
    | (diagnostic[["close", "last", "high", "low"]] <= 0).any(axis=1)
)
bad_range = (
    (diagnostic["high"] < diagnostic["low"])
    | (diagnostic["high"] < diagnostic["last"])
    | (diagnostic["low"] > diagnostic["last"])
)
close_outside = (
    (diagnostic["close"] < diagnostic["low"])
    | (diagnostic["close"] > diagnostic["high"])
)
zero_volume = diagnostic["volume"] == 0
missing_source_values = diagnostic[
    ["close", "last", "high", "low", "volume"]
].isna().any(axis=1)

# Investigate non-zero-volume rows where pClosing (close) falls outside
# the reported daily high/low. Do not alter or substitute source prices.
nonzero_close_outside = close_outside & (diagnostic["volume"] > 0)
last_inside_range = (
    (diagnostic["last"] >= diagnostic["low"])
    & (diagnostic["last"] <= diagnostic["high"])
)
close_last_delta_pct = (
    (diagnostic["close"] - diagnostic["last"])
    / diagnostic["last"].where(diagnostic["last"] != 0)
) * 100

print("\n===== OVERLAPPING DIAGNOSTIC COUNTS =====")
print("zero_volume_and_bad_price:", int((zero_volume & bad_price).sum()))
print("zero_volume_and_bad_range:", int((zero_volume & bad_range).sum()))
print("zero_volume_and_close_outside:", int((zero_volume & close_outside).sum()))
print("bad_price_and_bad_range:", int((bad_price & bad_range).sum()))
print("bad_price_and_close_outside:", int((bad_price & close_outside).sum()))
print("bad_range_and_close_outside:", int((bad_range & close_outside).sum()))
print("all_four_flags:", int((zero_volume & bad_price & bad_range & close_outside).sum()))

# Investigate non-zero-volume close/range mismatches without changing source values.
active_mismatch = (
    (diagnostic["volume"] > 0)
    & close_outside
    & diagnostic[["close", "last", "high", "low"]].notna().all(axis=1)
)
mismatch = diagnostic.loc[active_mismatch].copy()

# Compare mismatch dates with the official adjustment-event list.
adjustment_by_date = {}
for item in adjustment_rows:
    event_date = str(item.get("dEven", ""))
    if event_date:
        adjustment_by_date.setdefault(event_date, []).append(item)

mismatch_dates = set(
    diagnostic.loc[active_mismatch, "date"].dropna().astype("int64").astype(str)
)
overlap_dates = sorted(mismatch_dates.intersection(adjustment_by_date))
print("\\n===== PRICE ADJUSTMENT HISTORY CROSS-CHECK =====")
print("adjustment_status:", adjustment_status)
print("adjustment_records:", len(adjustment_rows))
print("adjustment_source_fields:", sorted(adjustment_rows[0].keys()) if adjustment_rows else [])
print("nonzero_close_outside_range_dates:", len(mismatch_dates))
print("mismatch_dates_with_adjustment_event:", len(overlap_dates))
print("mismatch_dates_without_adjustment_event:", len(mismatch_dates - set(overlap_dates)))
for event_date in overlap_dates[:20]:
    print(f"adjustment_overlap_{event_date}:", adjustment_by_date[event_date])

# Detailed audit of every adjustment event and the surrounding five
# available trading records on each side. This is diagnostic only.
def _safe_number(value):
    try:
        number = float(value)
        return number if np.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _api_price_snapshot(item):
    return {
        "date": str(item.get("dEven", "")),
        "pClosing": _safe_number(item.get("pClosing")),
        "pClosingNotAdjusted": _safe_number(item.get("pClosingNotAdjusted")),
        "pDrCotVal": _safe_number(item.get("pDrCotVal")),
        "priceMax": _safe_number(item.get("priceMax")),
        "priceMin": _safe_number(item.get("priceMin")),
        "priceYesterday": _safe_number(item.get("priceYesterday")),
        "qTotTran5J": _safe_number(item.get("qTotTran5J")),
    }


# Quantitative event-level cross-check. TSETMC event fields appear to
# describe the pre-adjustment reference close and its adjusted counterpart.
# Verify that interpretation independently against daily API records;
# report evidence only and never rewrite historical prices.
api_dates_sorted = sorted(
    [date for date in api_by_date if date.isdigit()],
    key=int
)

print("\\n===== PRICE ADJUSTMENT EVENT QUANTITATIVE SUMMARY =====")
event_summaries = []
for event in sorted(adjustment_rows, key=lambda item: str(item.get("dEven", ""))):
    event_date = str(event.get("dEven", ""))
    event_pos = next((i for i, d in enumerate(api_dates_sorted) if d == event_date), None)
    event_close = _safe_number(event.get("pClosing"))
    event_unadjusted = _safe_number(event.get("pClosingNotAdjusted"))
    if event_pos is None:
        summary = {"event_date": event_date, "daily_event_record_found": False}
        event_summaries.append(summary)
        print("adjustment_event_summary:", summary)
        continue

    event_daily = api_by_date[event_date]
    prior_active = None
    for prior_date in reversed(api_dates_sorted[:event_pos]):
        prior_item = api_by_date[prior_date]
        prior_volume = _safe_number(prior_item.get("qTotTran5J"))
        prior_close = _safe_number(prior_item.get("pClosing"))
        if prior_volume is not None and prior_volume > 0 and prior_close is not None:
            prior_active = (prior_date, prior_item)
            break

    daily_event_yesterday = _safe_number(event_daily.get("priceYesterday"))
    daily_event_close = _safe_number(event_daily.get("pClosing"))
    daily_event_last = _safe_number(event_daily.get("pDrCotVal"))
    prior_close = _safe_number(prior_active[1].get("pClosing")) if prior_active else None
    prior_last = _safe_number(prior_active[1].get("pDrCotVal")) if prior_active else None
    factor = (event_close / event_unadjusted
              if event_close is not None and event_unadjusted not in (None, 0)
              else None)
    implied_adjusted_prior = (prior_close * factor
                              if prior_close is not None and factor is not None
                              else None)
    summary = {
        "event_date": event_date,
        "daily_event_record_found": True,
        "previous_active_date": prior_active[0] if prior_active else None,
        "event_pClosing_adjusted_reference": event_close,
        "event_pClosingNotAdjusted_reference": event_unadjusted,
        "event_adjustment_factor": factor,
        "previous_daily_pClosing": prior_close,
        "previous_daily_pDrCotVal": prior_last,
        "previous_close_matches_event_unadjusted_reference": (
            prior_close is not None and event_unadjusted is not None
            and np.isclose(prior_close, event_unadjusted, rtol=1e-6, atol=0.01)
        ),
        "event_day_priceYesterday": daily_event_yesterday,
        "event_day_yesterday_matches_adjusted_event_reference": (
            daily_event_yesterday is not None and event_close is not None
            and np.isclose(daily_event_yesterday, event_close, rtol=1e-6, atol=0.01)
        ),
        "event_day_pClosing": daily_event_close,
        "event_day_pDrCotVal": daily_event_last,
        "previous_close_after_event_factor": implied_adjusted_prior,
        "adjusted_prior_matches_event_reference": (
            implied_adjusted_prior is not None and event_close is not None
            and np.isclose(implied_adjusted_prior, event_close, rtol=1e-6, atol=0.01)
        ),
    }
    event_summaries.append(summary)
    print("adjustment_event_summary:", summary)

print("adjustment_events_with_previous_close_match:", sum(
    bool(item.get("previous_close_matches_event_unadjusted_reference"))
    for item in event_summaries
))
print("adjustment_events_with_yesterday_reference_match:", sum(
    bool(item.get("event_day_yesterday_matches_adjusted_event_reference"))
    for item in event_summaries
))
print("adjustment_events_with_factor_match:", sum(
    bool(item.get("adjusted_prior_matches_event_reference"))
    for item in event_summaries
))


# Hypothesis test: historical pClosing may be adjusted by later corporate
# events while priceMax/priceMin/pDrCotVal remain on another price basis.
# Build a diagnostic cumulative factor for each date using only later events.
# Never mutate raw columns or feed these values into indicators.
valid_event_factors = []
for event in sorted(adjustment_rows, key=lambda item: str(item.get("dEven", ""))):
    event_date = str(event.get("dEven", ""))
    adjusted_ref = _safe_number(event.get("pClosing"))
    unadjusted_ref = _safe_number(event.get("pClosingNotAdjusted"))
    if (event_date.isdigit() and adjusted_ref is not None
            and unadjusted_ref not in (None, 0) and adjusted_ref > 0):
        valid_event_factors.append((event_date, adjusted_ref / unadjusted_ref))

diagnostic["date_text"] = diagnostic["date"].apply(
    lambda value: str(int(value)) if pd.notna(value) and value > 0 else ""
)
def _later_event_factor(date_text):
    factor = 1.0
    for event_date, event_factor in valid_event_factors:
        if date_text and event_date > date_text:
            factor *= event_factor
    return factor

diagnostic["cumulative_later_adjustment_factor"] = diagnostic["date_text"].apply(
    _later_event_factor
)
diagnostic["close_normalized_unadjusted_hypothesis"] = (
    diagnostic["close"] /
    diagnostic["cumulative_later_adjustment_factor"].replace(0, np.nan)
)
diagnostic["close_adjusted_hypothesis"] = (
    diagnostic["close"] * diagnostic["cumulative_later_adjustment_factor"]
)
diagnostic["high_adjusted_hypothesis"] = (
    diagnostic["high"] * diagnostic["cumulative_later_adjustment_factor"]
)
diagnostic["low_adjusted_hypothesis"] = (
    diagnostic["low"] * diagnostic["cumulative_later_adjustment_factor"]
)
diagnostic["last_adjusted_hypothesis"] = (
    diagnostic["last"] * diagnostic["cumulative_later_adjustment_factor"]
)

raw_active = (
    (diagnostic["volume"] > 0)
    & diagnostic[["close", "last", "high", "low"]].notna().all(axis=1)
)
raw_close_outside = (
    (diagnostic["close"] < diagnostic["low"])
    | (diagnostic["close"] > diagnostic["high"])
)
normalized_close_outside = (
    (diagnostic["close_normalized_unadjusted_hypothesis"] < diagnostic["low"])
    | (diagnostic["close_normalized_unadjusted_hypothesis"] > diagnostic["high"])
)
adjusted_close_outside = (
    (diagnostic["close_adjusted_hypothesis"] < diagnostic["low_adjusted_hypothesis"])
    | (diagnostic["close_adjusted_hypothesis"] > diagnostic["high_adjusted_hypothesis"])
)
mismatch_diagnostic = diagnostic.loc[raw_active & raw_close_outside].copy()

print("\\n===== CUMULATIVE ADJUSTMENT HYPOTHESIS TEST =====")
print("valid_adjustment_factors:", len(valid_event_factors))
print("rows_with_later_adjustment_factor:", int(
    (diagnostic["cumulative_later_adjustment_factor"].sub(1).abs() > 1e-12).sum()
))
print("raw_nonzero_close_outside_range:", int((raw_active & raw_close_outside).sum()))
print("mismatches_resolved_by_normalizing_close_only:", int(
    (raw_active & raw_close_outside & ~normalized_close_outside).sum()
))
print("mismatches_still_outside_after_close_normalization:", int(
    (raw_active & raw_close_outside & normalized_close_outside).sum()
))
print("mismatches_outside_after_uniform_adjustment_all_ohlc:", int(
    (raw_active & adjusted_close_outside).sum()
))
if not mismatch_diagnostic.empty:
    show_cols = [
        "date", "close", "last", "high", "low", "volume",
        "cumulative_later_adjustment_factor",
        "close_normalized_unadjusted_hypothesis",
        "close_adjusted_hypothesis",
        "high_adjusted_hypothesis", "low_adjusted_hypothesis"
    ]
    print("adjustment_hypothesis_samples:")
    print(mismatch_diagnostic[show_cols].head(20).to_string(index=False))

print("\\n===== DETAILED PRICE ADJUSTMENT EVENT AUDIT =====")
print("event_count:", len(adjustment_rows))
api_dates_sorted = sorted(
    [date for date in api_by_date if date.isdigit()],
    key=int
)
for event_index, event in enumerate(
    sorted(adjustment_rows, key=lambda item: str(item.get("dEven", ""))), start=1
):
    event_date = str(event.get("dEven", ""))
    print(f"\\nADJUSTMENT_EVENT_{event_index}:")
    print("event_fields:", event)
    print("event_price_values:", {
        "pClosing": _safe_number(event.get("pClosing")),
        "pClosingNotAdjusted": _safe_number(event.get("pClosingNotAdjusted")),
    })

    if event_date not in api_dates_sorted:
        print("event_date_found_in_daily_history:", False)
        continue

    event_position = api_dates_sorted.index(event_date)
    start = max(0, event_position - 5)
    end = min(len(api_dates_sorted), event_position + 6)
    print("event_date_found_in_daily_history:", True)
    print("window_record_count:", end - start)
    print("window_records_before_event:", event_position - start)
    print("window_records_after_event:", end - event_position - 1)
    for window_date in api_dates_sorted[start:end]:
        snapshot = _api_price_snapshot(api_by_date[window_date])
        snapshot["relative_to_event"] = (
            "EVENT" if window_date == event_date
            else ("BEFORE" if int(window_date) < int(event_date) else "AFTER")
        )
        print("daily_record:", snapshot)

    # Check whether the event's adjusted/unadjusted closing values match
    # the daily API on the event date or the immediately adjacent records.
    event_close = _safe_number(event.get("pClosing"))
    event_unadjusted = _safe_number(event.get("pClosingNotAdjusted"))
    candidates = []
    for window_date in api_dates_sorted[start:end]:
        daily = api_by_date[window_date]
        daily_close = _safe_number(daily.get("pClosing"))
        if daily_close is None:
            continue
        candidates.append({
            "date": window_date,
            "daily_pClosing": daily_close,
            "matches_event_pClosing": (
                event_close is not None and np.isclose(daily_close, event_close)
            ),
            "matches_event_pClosingNotAdjusted": (
                event_unadjusted is not None
                and np.isclose(daily_close, event_unadjusted)
            ),
        })
    print("event_value_matches_in_window:", candidates)
mismatch["close_minus_last"] = mismatch["close"] - mismatch["last"]
mismatch["close_vs_last_pct"] = (
    mismatch["close_minus_last"] / mismatch["last"].where(mismatch["last"] != 0)
) * 100
mismatch["close_minus_high"] = mismatch["close"] - mismatch["high"]
mismatch["close_minus_low"] = mismatch["close"] - mismatch["low"]
mismatch["range_width"] = mismatch["high"] - mismatch["low"]

print("\\n===== NONZERO-VOLUME CLOSE/RANGE INVESTIGATION =====")
print("nonzero_volume_close_outside_count:", len(mismatch))
if not mismatch.empty:
    print("close_minus_last_describe:")
    print(mismatch["close_minus_last"].describe().to_string())
    print("close_vs_last_pct_describe:")
    print(mismatch["close_vs_last_pct"].describe().to_string())
    print("close_minus_high_describe:")
    print(mismatch["close_minus_high"].describe().to_string())
    print("close_minus_low_describe:")
    print(mismatch["close_minus_low"].describe().to_string())
    print("range_width_value_counts_top10:")
    print(mismatch["range_width"].value_counts().head(10).to_string())
    investigation_columns = [
        "date", "close", "last", "high", "low", "volume",
        "close_minus_last", "close_vs_last_pct",
        "close_minus_high", "close_minus_low"
    ]
    print("earliest_mismatch_samples:")
    print(mismatch.sort_values("date")[investigation_columns].head(12).to_string(index=False))
    print("largest_absolute_close_last_gap_samples:")
    largest_gap = mismatch.reindex(
        mismatch["close_minus_last"].abs().sort_values(ascending=False).index
    )
    print(largest_gap[investigation_columns].head(12).to_string(index=False))

sample_columns = ["date", "close", "last", "high", "low", "volume"]
for label, mask in [
    ("ZERO VOLUME", zero_volume),
    ("BAD PRICE", bad_price),
    ("BAD HIGH LOW LAST", bad_range),
    ("CLOSE OUTSIDE HIGH LOW", close_outside)
]:
    print(f"\n===== SAMPLE: {label} (up to 8 rows) =====")
    sample_rows = diagnostic.loc[mask, sample_columns].head(8)
    if sample_rows.empty:
        print("No rows.")
    else:
        print(sample_rows.to_string(index=False))

print("\n===== NONZERO-VOLUME CLOSE OUTSIDE RANGE ANALYSIS =====")
print("nonzero_volume_close_outside:", int(nonzero_close_outside.sum()))
print("close_outside_but_last_inside_range:", int((nonzero_close_outside & last_inside_range).sum()))
print("close_outside_and_last_outside_range:", int((nonzero_close_outside & ~last_inside_range).sum()))
print("rows_with_missing_source_values:", int(missing_source_values.sum()))
print("close_equals_last:", int((diagnostic["close"] == diagnostic["last"]).sum()))
print("close_differs_from_last_nonzero_volume:", int(
    ((diagnostic["close"] != diagnostic["last"]) & (diagnostic["volume"] > 0)).sum()
))

comparison_columns = ["date", "close", "last", "high", "low", "volume"]
comparison = diagnostic.loc[nonzero_close_outside, comparison_columns].copy()
comparison["close_minus_last"] = comparison["close"] - comparison["last"]
comparison["close_vs_last_pct"] = close_last_delta_pct.loc[nonzero_close_outside]
comparison["last_inside_range"] = last_inside_range.loc[nonzero_close_outside]

print("\n===== SAMPLE: NONZERO VOLUME CLOSE OUTSIDE RANGE (up to 20 rows) =====")
if comparison.empty:
    print("No rows.")
else:
    print(comparison.head(20).to_string(index=False))

print("\n===== CLOSE/LAST DIFFERENCE SUMMARY (NONZERO VOLUME) =====")
nonzero = diagnostic.loc[diagnostic["volume"] > 0].copy()
delta = nonzero["close"] - nonzero["last"]
pct = (delta / nonzero["last"].where(nonzero["last"] != 0)) * 100
if not nonzero.empty:
    print("close_minus_last_min:", delta.min())
    print("close_minus_last_median:", delta.median())
    print("close_minus_last_max:", delta.max())
    print("close_vs_last_pct_median:", pct.median())
    print("close_vs_last_pct_min:", pct.min())
    print("close_vs_last_pct_max:", pct.max())


# TAL (Trading At Last) volume audit.
# Diagnostic only: inspect time parsing and canceled-trade flags without
# changing source OHLCV or indicator inputs.
print("\\n===== TAL INTRADAY VOLUME AUDIT V3 =====")
TAL_START_DATE = "20251111"
TAL_START_TIME = 124500
TAL_END_TIME = 130000

def _classify_canceled(value):
    if isinstance(value, (bool, np.bool_)):
        return "canceled" if bool(value) else "valid"
    if value is None:
        return "unknown"
    if isinstance(value, (int, float, np.integer, np.floating)):
        if not np.isfinite(float(value)):
            return "unknown"
        if float(value) == 0:
            return "valid"
        if float(value) == 1:
            return "canceled"
        return "unknown"
    normalized = str(value).strip().lower()
    if normalized in {"false", "0", "no", "n", "valid"}:
        return "valid"
    if normalized in {"true", "1", "yes", "y", "canceled", "cancelled"}:
        return "canceled"
    return "unknown"

tal_audit_summary = {
    "tal_start_date": TAL_START_DATE,
    "tal_window": "12:45:00-13:00:00",
    "tested_dates": 0,
    "trade_history_available_dates": 0,
    "dates_with_tal_trades_any_status": 0,
    "dates_with_valid_tal_trades": 0,
    "daily_volume_matches_valid_trades": 0,
    "daily_volume_matches_all_non_canceled_unknown_trades": 0,
    "daily_volume_comparison_unresolved": 0,
}
tal_candidate_dates = [
    str(item.get("dEven", ""))
    for item in sorted(api_rows, key=lambda x: str(x.get("dEven", "")), reverse=True)
    if str(item.get("dEven", "")).isdigit()
    and str(item.get("dEven", "")) >= TAL_START_DATE
][:5]

for tal_date in tal_candidate_dates:
    daily_item = api_by_date.get(tal_date, {})
    daily_volume = _safe_number(daily_item.get("qTotTran5J"))
    daily_trade_count = _safe_number(daily_item.get("zTotTran"))
    daily_value = _safe_number(daily_item.get("qTotCap"))
    trade_url = (
        f"https://cdn.tsetmc.com/api/Trade/GetTradeHistory/"
        f"{row['ins_code']}/{tal_date}/false"
    )
    try:
        trade_response = requests.get(
            trade_url,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            timeout=(8, 20),
        )
        trade_response.raise_for_status()
        trade_payload = trade_response.json()
        trade_rows = trade_payload.get("tradeHistory", [])
        if not isinstance(trade_rows, list):
            raise ValueError("tradeHistory is not a list")
    except (requests.RequestException, ValueError, TypeError) as exc:
        print("tal_trade_history_unavailable:", tal_date, repr(exc))
        tal_audit_summary["tested_dates"] += 1
        tal_audit_summary["daily_volume_comparison_unresolved"] += 1
        continue

    summary_rows = []
    summary_status = "UNAVAILABLE"
    summary_url = f"https://cdn.tsetmc.com/api/Trade/GetTradeHistory/{row['ins_code']}/{tal_date}/true"
    try:
        summary_response = requests.get(summary_url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=(8, 20))
        summary_response.raise_for_status()
        summary_rows = summary_response.json().get("tradeHistory", [])
        if not isinstance(summary_rows, list):
            raise ValueError("summary tradeHistory is not a list")
        summary_status = "OK"
    except (requests.RequestException, ValueError, TypeError) as exc:
        print("tal_summary_trade_history_unavailable:", tal_date, repr(exc))

    buckets = {
        "regular": {"valid": 0.0, "canceled": 0.0, "unknown": 0.0, "count": 0},
        "tal": {"valid": 0.0, "canceled": 0.0, "unknown": 0.0, "count": 0},
        "after_tal": {"valid": 0.0, "canceled": 0.0, "unknown": 0.0, "count": 0},
    }
    canceled_values = {}
    time_values = {}
    unknown_time_or_volume = 0
    raw_volume_sum = 0.0
    raw_value_sum = 0.0
    valid_value_sum = 0.0

    for trade in trade_rows:
        raw_time = trade.get("hEven")
        raw_canceled = trade.get("canceled")
        canceled_class = _classify_canceled(raw_canceled)
        canceled_values[str(raw_canceled)] = canceled_values.get(str(raw_canceled), 0) + 1

        trade_time = _safe_number(raw_time)
        trade_volume = _safe_number(trade.get("qTitTran"))
        if trade_time is None or trade_volume is None:
            unknown_time_or_volume += 1
            continue

        raw_volume_sum += trade_volume
        trade_price = _safe_number(trade.get("pTran"))
        if trade_price is not None:
            raw_value_sum += trade_price * trade_volume
        time_int = int(trade_time)
        time_values[str(raw_time)] = time_values.get(str(raw_time), 0) + 1

        if time_int < TAL_START_TIME:
            bucket_name = "regular"
        elif TAL_START_TIME <= time_int <= TAL_END_TIME:
            bucket_name = "tal"
        else:
            bucket_name = "after_tal"

        buckets[bucket_name][canceled_class] += trade_volume
        buckets[bucket_name]["count"] += 1
        if canceled_class == "valid" and trade_price is not None:
            valid_value_sum += trade_price * trade_volume

    valid_total = sum(v["valid"] for v in buckets.values())
    non_canceled_unknown_total = valid_total + sum(
        v["unknown"] for v in buckets.values()
    )
    tal_any_count = sum(
        buckets["tal"][status] > 0 for status in ("valid", "canceled", "unknown")
    )
    tal_valid_volume = buckets["tal"]["valid"]

    all_valid_match = (
        daily_volume is not None
        and np.isclose(daily_volume, valid_total, rtol=1e-6, atol=1)
    )
    non_canceled_unknown_match = (
        daily_volume is not None
        and np.isclose(daily_volume, non_canceled_unknown_total, rtol=1e-6, atol=1)
    )

    tal_audit_summary["tested_dates"] += 1
    tal_audit_summary["trade_history_available_dates"] += 1
    if tal_any_count:
        tal_audit_summary["dates_with_tal_trades_any_status"] += 1
    if tal_valid_volume > 0:
        tal_audit_summary["dates_with_valid_tal_trades"] += 1
    if all_valid_match:
        tal_audit_summary["daily_volume_matches_valid_trades"] += 1
    elif non_canceled_unknown_match:
        tal_audit_summary["daily_volume_matches_all_non_canceled_unknown_trades"] += 1
    else:
        tal_audit_summary["daily_volume_comparison_unresolved"] += 1

    # Compare the two endpoint modes structurally, not just by total volume.
    def _endpoint_profile(rows):
        volumes = [_safe_number(t.get("qTitTran")) for t in rows]
        prices = [_safe_number(t.get("pTran")) for t in rows]
        times = [_safe_number(t.get("hEven")) for t in rows]
        valid_pairs = [
            (int(v), int(p), str(t.get("hEven", "")))
            for t, v, p in zip(rows, volumes, prices)
            if v is not None and p is not None
        ]
        signatures = [
            (str(t.get("hEven", "")), str(t.get("pTran", "")),
             str(t.get("qTitTran", "")))
            for t in rows
        ]
        return {
            "rows": len(rows),
            "fields": sorted(rows[0].keys()) if rows else [],
            "volume_sum": sum(v for v in volumes if v is not None),
            "value_sum_price_times_volume": sum(p * v for v, p, _ in valid_pairs),
            "rows_with_volume": sum(v is not None for v in volumes),
            "rows_with_price_and_volume": len(valid_pairs),
            "distinct_times": len({t for t in times if t is not None}),
            "time_min_max": (
                min((int(t) for t in times if t is not None), default=None),
                max((int(t) for t in times if t is not None), default=None),
            ),
            "duplicate_price_time_volume_signatures": (
                len(signatures) - len(set(signatures))
            ),
            "sample_rows": rows[:2],
        }

    false_profile = _endpoint_profile(trade_rows)
    true_profile = _endpoint_profile(summary_rows)
    false_signatures = {
        (str(t.get("hEven", "")), str(t.get("pTran", "")),
         str(t.get("qTitTran", ""))) for t in trade_rows
    }
    true_signatures = {
        (str(t.get("hEven", "")), str(t.get("pTran", "")),
         str(t.get("qTitTran", ""))) for t in summary_rows
    }
    print("tal_endpoint_mode_comparison:", {
        "date": tal_date,
        "false_profile": false_profile,
        "true_profile": true_profile,
        "shared_price_time_volume_signatures": len(false_signatures & true_signatures),
        "false_only_signatures": len(false_signatures - true_signatures),
        "true_only_signatures": len(true_signatures - false_signatures),
        "exact_signature_sets_equal": false_signatures == true_signatures,
    })

    # Determine which row the summary endpoint retains for each timestamp.
    # This tests first/last-row selection and per-second volume aggregation.
    false_by_time = {}
    for trade in trade_rows:
        time_key = str(trade.get("hEven", ""))
        false_by_time.setdefault(time_key, []).append(trade)

    true_by_time = {}
    for trade in summary_rows:
        time_key = str(trade.get("hEven", ""))
        true_by_time.setdefault(time_key, []).append(trade)

    selection_counts = {
        "matches_first_false_row": 0,
        "matches_last_false_row": 0,
        "matches_both_first_and_last": 0,
        "matches_neither_first_nor_last": 0,
        "true_timestamp_missing_in_false": 0,
        "true_timestamp_has_multiple_true_rows": 0,
    }
    per_timestamp_examples = []
    false_group_volume_sum = 0.0
    true_group_volume_sum = 0.0
    group_volume_match_count = 0
    group_volume_mismatch_count = 0

    for time_key, group in false_by_time.items():
        group_volumes = [
            _safe_number(item.get("qTitTran")) for item in group
        ]
        group_volume = sum(v for v in group_volumes if v is not None)
        false_group_volume_sum += group_volume
        selected = true_by_time.get(time_key, [])
        if len(selected) == 1:
            selected_volume = _safe_number(selected[0].get("qTitTran"))
            if selected_volume is not None:
                true_group_volume_sum += selected_volume
                if np.isclose(selected_volume, group_volume, rtol=1e-9, atol=1):
                    group_volume_match_count += 1
                else:
                    group_volume_mismatch_count += 1

    for time_key, selected_rows in true_by_time.items():
        group = false_by_time.get(time_key, [])
        if not group:
            selection_counts["true_timestamp_missing_in_false"] += 1
            continue
        if len(selected_rows) != 1:
            selection_counts["true_timestamp_has_multiple_true_rows"] += 1
            continue

        selected = selected_rows[0]
        signature = (
            str(selected.get("hEven", "")),
            str(selected.get("pTran", "")),
            str(selected.get("qTitTran", "")),
        )
        group_signatures = [
            (str(item.get("hEven", "")), str(item.get("pTran", "")),
             str(item.get("qTitTran", "")))
            for item in group
        ]
        first_match = signature == group_signatures[0]
        last_match = signature == group_signatures[-1]
        if first_match and last_match:
            selection_counts["matches_both_first_and_last"] += 1
        elif first_match:
            selection_counts["matches_first_false_row"] += 1
        elif last_match:
            selection_counts["matches_last_false_row"] += 1
        else:
            selection_counts["matches_neither_first_nor_last"] += 1

        if len(per_timestamp_examples) < 8:
            selected_n = _safe_number(selected.get("nTran"))
            group_n = [_safe_number(item.get("nTran")) for item in group]
            per_timestamp_examples.append({
                "hEven": time_key,
                "false_rows_at_time": len(group),
                "selected_nTran": selected.get("nTran"),
                "false_nTran_min_max": (
                    min((n for n in group_n if n is not None), default=None),
                    max((n for n in group_n if n is not None), default=None),
                ),
                "selected_qTitTran": selected.get("qTitTran"),
                "false_group_volume_sum": sum(
                    (_safe_number(item.get("qTitTran")) or 0)
                    for item in group
                ),
                "selected_is_first": first_match,
                "selected_is_last": last_match,
            })

    # Audit transaction sequence numbers (nTran) and their continuity.
    # This is diagnostic only; it does not alter daily volume or OHLCV.
    ntran_values = [
        int(n) for trade in trade_rows
        if (n := _safe_number(trade.get("nTran"))) is not None
    ]
    ntran_unique = sorted(set(ntran_values))
    ntran_gaps = [
        (left, right, right - left - 1)
        for left, right in zip(ntran_unique, ntran_unique[1:])
        if right - left > 1
    ]
    ntran_duplicate_count = len(ntran_values) - len(ntran_unique)

    # Inspect repeated nTran rows before deciding whether they are duplicate
    # executions, split fills, or API artifacts. Diagnostic only: never drop rows.
    ntran_groups = {}
    for trade in trade_rows:
        n_value = _safe_number(trade.get("nTran"))
        if n_value is not None:
            ntran_groups.setdefault(int(n_value), []).append(trade)
    repeated_ntran_groups = {
        key: group for key, group in ntran_groups.items() if len(group) > 1
    }
    duplicate_ntran_extra_rows = [
        item for group in repeated_ntran_groups.values() for item in group[1:]
    ]
    duplicate_ntran_extra_volume = sum(
        (_safe_number(item.get("qTitTran")) or 0)
        for item in duplicate_ntran_extra_rows
    )
    duplicate_ntran_group_volume = sum(
        sum((_safe_number(item.get("qTitTran")) or 0) for item in group)
        for group in repeated_ntran_groups.values()
    )
    exact_duplicate_row_count = len(trade_rows) - len({
        tuple(str(item.get(field, "")) for field in sorted(item.keys()))
        for item in trade_rows
    })
    repeated_ntran_examples = []
    for n_value, group in list(sorted(repeated_ntran_groups.items()))[:12]:
        repeated_ntran_examples.append({
            "nTran": n_value,
            "row_count": len(group),
            "times": [item.get("hEven") for item in group],
            "prices": [item.get("pTran") for item in group],
            "volumes": [item.get("qTitTran") for item in group],
            "total_volume": sum((_safe_number(item.get("qTitTran")) or 0) for item in group),
        })
    ntran_expected_span = (
        ntran_unique[-1] - ntran_unique[0] + 1 if ntran_unique else 0
    )
    ntran_missing_in_span = max(0, ntran_expected_span - len(ntran_unique))

    true_selected_ntran_positions = {
        "minimum_nTran_in_timestamp_group": 0,
        "maximum_nTran_in_timestamp_group": 0,
        "interior_nTran_in_timestamp_group": 0,
        "nTran_missing_or_unparseable": 0,
    }
    for time_key, selected_rows in true_by_time.items():
        group = false_by_time.get(time_key, [])
        if len(selected_rows) != 1 or not group:
            continue
        selected_n = _safe_number(selected_rows[0].get("nTran"))
        group_n = [
            _safe_number(item.get("nTran")) for item in group
        ]
        group_n = [int(n) for n in group_n if n is not None]
        if selected_n is None or not group_n:
            true_selected_ntran_positions["nTran_missing_or_unparseable"] += 1
        elif int(selected_n) == min(group_n):
            true_selected_ntran_positions["minimum_nTran_in_timestamp_group"] += 1
        elif int(selected_n) == max(group_n):
            true_selected_ntran_positions["maximum_nTran_in_timestamp_group"] += 1
        else:
            true_selected_ntran_positions["interior_nTran_in_timestamp_group"] += 1

    print("tal_ntran_sequence_audit:", {
        "date": tal_date,
        "detail_rows": len(trade_rows),
        "nTran_parsed_rows": len(ntran_values),
        "nTran_unique_values": len(ntran_unique),
        "nTran_duplicate_rows": ntran_duplicate_count,
        "nTran_min_max": (
            (ntran_unique[0], ntran_unique[-1]) if ntran_unique else None
        ),
        "nTran_expected_count_if_contiguous": ntran_expected_span,
        "nTran_missing_values_inside_observed_span": ntran_missing_in_span,
        "nTran_gap_count": len(ntran_gaps),
        "nTran_gap_examples": ntran_gaps[:12],
        "daily_zTotTran": daily_trade_count,
        "daily_zTotTran_minus_detail_rows": (
            daily_trade_count - len(trade_rows)
            if daily_trade_count is not None else None
        ),
        "daily_zTotTran_minus_unique_nTran": (
            daily_trade_count - len(ntran_unique)
            if daily_trade_count is not None else None
        ),
        "true_selected_nTran_positions_within_timestamp_group": true_selected_ntran_positions,
    })

    print("tal_repeated_ntran_detail_audit:", {
        "date": tal_date,
        "repeated_nTran_group_count": len(repeated_ntran_groups),
        "extra_rows_beyond_one_per_nTran": len(duplicate_ntran_extra_rows),
        "extra_rows_volume_sum": duplicate_ntran_extra_volume,
        "all_rows_in_repeated_groups_volume_sum": duplicate_ntran_group_volume,
        "exact_duplicate_full_row_count": exact_duplicate_row_count,
        "daily_volume_minus_detail_volume": (
            daily_volume - raw_volume_sum if daily_volume is not None else None
        ),
        "repeated_nTran_examples": repeated_ntran_examples,
    })

    print("tal_timestamp_selection_audit:", {
        "date": tal_date,
        "false_distinct_timestamps": len(false_by_time),
        "true_distinct_timestamps": len(true_by_time),
        "selection_counts": selection_counts,
        "false_volume_sum_grouped_by_timestamp": false_group_volume_sum,
        "true_volume_sum_one_selected_row_per_timestamp": true_group_volume_sum,
        "timestamps_where_selected_volume_equals_group_total": group_volume_match_count,
        "timestamps_where_selected_volume_differs_from_group_total": group_volume_mismatch_count,
        "timestamp_examples": per_timestamp_examples,
    })

    print("tal_date_audit_v2:", {
        "date": tal_date,
        "daily_api_volume_qTotTran5J": daily_volume,
        "daily_api_trade_count_zTotTran": daily_trade_count,
        "daily_api_value_qTotCap": daily_value,
        "daily_trade_count_minus_detail_rows": daily_trade_count - len(trade_rows) if daily_trade_count is not None else None,
        "detail_trade_value_sum_price_times_volume": raw_value_sum,
        "valid_trade_value_sum_price_times_volume": valid_value_sum,
        "daily_value_minus_detail_trade_value": daily_value - raw_value_sum if daily_value is not None else None,
        "summary_endpoint_status": summary_status,
        "summary_endpoint_rows": len(summary_rows),
        "summary_endpoint_volume_sum": sum((_safe_number(t.get("qTitTran")) or 0) for t in summary_rows),
        "trade_history_rows": len(trade_rows),
        "raw_qTitTran_sum_all_statuses": raw_volume_sum,
        "regular_session": buckets["regular"],
        "tal_12_45_to_13_00": buckets["tal"],
        "after_tal": buckets["after_tal"],
        "valid_trade_volume_all_sessions": valid_total,
        "valid_plus_unknown_volume_all_sessions": non_canceled_unknown_total,
        "canceled_flag_value_counts": canceled_values,
        "unknown_time_or_volume_rows": unknown_time_or_volume,
        "daily_volume_matches_valid_trades": all_valid_match,
        "daily_volume_matches_valid_plus_unknown_trades": non_canceled_unknown_match,
        "daily_minus_valid_volume": (
            daily_volume - valid_total if daily_volume is not None else None
        ),
        "trade_history_fields": sorted(trade_rows[0].keys()) if trade_rows else [],
        "hEven_sample_min_max": (
            min(time_values, key=lambda x: int(float(x))) if time_values else None,
            max(time_values, key=lambda x: int(float(x))) if time_values else None,
        ),
        "hEven_distinct_sample": list(time_values.items())[:8],
    })

print("tal_audit_summary_v3:", tal_audit_summary)
print("TAL V3 audit is diagnostic only; raw daily prices and volume are unchanged.")

# Multi-symbol, multi-date cancellation audit.
# This is diagnostic only: no trade rows are removed and no OHLCV is changed.
print("\n===== MULTI-SYMBOL CANCELLATION AUDIT =====")
CANCEL_AUDIT_START_DATE = "20251111"
CANCEL_AUDIT_SYMBOL_LIMIT = 12
CANCEL_AUDIT_DAYS_PER_SYMBOL = 3

# The regular market-watch snapshot can be sparse (in this run it contained
# only خودرو), so resolve a controlled list of common cash-equity symbols
# through TSETMC instrument search instead of assuming market-watch is complete.
CANCEL_AUDIT_SYMBOLS = [
    "خودرو", "وبملت", "فملی", "شستا", "وتجارت", "خساپا",
    "ذوب", "فولاد", "شبندر", "خگستر", "شپنا", "پارس",
]
audit_instruments = []
seen_ins_codes = set()

for requested_symbol in CANCEL_AUDIT_SYMBOLS[:CANCEL_AUDIT_SYMBOL_LIMIT]:
    search_url = (
        "https://cdn.tsetmc.com/api/Instrument/GetInstrumentSearch/"
        + requests.utils.quote(requested_symbol)
    )
    try:
        search_response = requests.get(
            search_url,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            timeout=(8, 20),
        )
        search_response.raise_for_status()
        search_rows = search_response.json().get("instrumentSearch", [])
        exact_matches = [
            item for item in search_rows
            if str(item.get("lVal18AFC", "")).strip() == requested_symbol
            and str(item.get("flow", "")) in ("1", "2")
        ]
        if not exact_matches:
            print("cancel_audit_symbol_not_found:", requested_symbol)
            continue

        # Prefer the main instrument code and retain only one exact symbol.
        candidate = exact_matches[0]
        code = str(candidate.get("insCode") or "")
        if not code or code in seen_ins_codes:
            continue
        audit_instruments.append({
            "symbol": requested_symbol,
            "ins_code": code,
        })
        seen_ins_codes.add(code)
        print("cancel_audit_symbol_resolved:", {
            "symbol": requested_symbol,
            "insCode": code,
            "flow": candidate.get("flow"),
            "flowTitle": candidate.get("flowTitle"),
        })

        # Diagnostic-only audit of all TSETMC related instrument codes.
        # These aliases may represent different trading boards or instrument
        # states; none is assumed to be a block instrument without evidence.
        related_code_roles = {
            "primary": candidate.get("insCode"),
            "secondary": candidate.get("insCode2"),
            "tertiary": candidate.get("insCode3"),
            "quaternary": candidate.get("insCode4"),
        }
        related_code_seen = set()
        for code_role, related_code in related_code_roles.items():
            related_code = str(related_code or "").strip()
            if not related_code or related_code in related_code_seen:
                continue
            related_code_seen.add(related_code)
            related_audit = {
                "requested_symbol": requested_symbol,
                "role": code_role,
                "insCode": related_code,
                "identity_status": "UNAVAILABLE",
                "daily_status": "UNAVAILABLE",
            }
            try:
                identity_response = requests.get(
                    "https://cdn.tsetmc.com/api/Instrument/GetInstrumentIdentity/"
                    + related_code,
                    headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
                    timeout=(8, 20),
                )
                identity_response.raise_for_status()
                identity_payload = identity_response.json()
                identity = identity_payload.get("instrumentIdentity", {})
                if not isinstance(identity, dict):
                    raise ValueError("instrumentIdentity is not an object")
                related_audit["identity_status"] = "OK"
                related_audit["identity"] = {
                    key: identity.get(key)
                    for key in (
                        "lVal18AFC", "lVal30", "cValMne", "cIsin",
                        "instrumentID", "flow", "flowTitle",
                        "cgrValCot", "cgrValCotTitle", "yMarNSC",
                        "baseVol", "zTitad",
                    )
                }
            except Exception as exc:
                related_audit["identity_error"] = repr(exc)
            try:
                related_daily_response = requests.get(
                    "https://cdn.tsetmc.com/api/ClosingPrice/"
                    f"GetClosingPriceDailyList/{related_code}/0",
                    headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
                    timeout=(8, 20),
                )
                related_daily_response.raise_for_status()
                related_daily_payload = related_daily_response.json()
                related_daily_rows = related_daily_payload.get("closingPriceDaily", [])
                if not isinstance(related_daily_rows, list):
                    raise ValueError("closingPriceDaily is not a list")
                related_audit["daily_status"] = "OK"
                related_audit["recent_daily"] = [
                    {
                        "date": str(item.get("dEven")),
                        "volume": item.get("qTotTran5J"),
                        "trade_count": item.get("zTotTran"),
                        "value": item.get("qTotCap"),
                    }
                    for item in related_daily_rows[:5]
                ]
            except Exception as exc:
                related_audit["daily_error"] = repr(exc)
            print("multi_symbol_related_instrument_audit:", related_audit)
            time.sleep(0.08)
    except (requests.RequestException, ValueError, TypeError) as exc:
        print("cancel_audit_symbol_search_failed:", requested_symbol, repr(exc))
    time.sleep(0.1)

# Always retain the originally investigated instrument if search did not resolve it.
if str(row["ins_code"]) not in seen_ins_codes:
    audit_instruments.append({
        "symbol": str(row["symbol"]),
        "ins_code": str(row["ins_code"]),
    })
    seen_ins_codes.add(str(row["ins_code"]))

cancel_audit_summary = {
    "symbols_selected": len(audit_instruments),
    "symbol_date_checks": 0,
    "history_successes": 0,
    "history_failures": 0,
    "dates_with_canceled_rows": 0,
    "dates_with_unknown_status_rows": 0,
    "dates_all_rows_flagged_canceled": 0,
    "dates_with_zero_daily_volume_but_detail_rows": 0,
    "dates_where_detail_volume_exceeds_daily": 0,
    "dates_where_daily_volume_exceeds_detail": 0,
}

cancel_audit_results = []

for instrument in audit_instruments:
    instrument_code = str(instrument["ins_code"])
    instrument_symbol = str(instrument["symbol"])
    daily_url = (
        "https://cdn.tsetmc.com/api/ClosingPrice/"
        f"GetClosingPriceDailyList/{instrument_code}/0"
    )

    try:
        daily_response = requests.get(
            daily_url,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            timeout=(8, 20),
        )
        daily_response.raise_for_status()
        daily_payload = daily_response.json()
        instrument_daily_rows = daily_payload.get("closingPriceDaily", [])
        if not isinstance(instrument_daily_rows, list):
            raise ValueError("closingPriceDaily is not a list")
    except (requests.RequestException, ValueError, TypeError) as exc:
        print("cancel_audit_daily_history_unavailable:", instrument_symbol, repr(exc))
        cancel_audit_summary["history_failures"] += 1
        continue

    candidate_days = [
        item for item in instrument_daily_rows
        if str(item.get("dEven", "")).isdigit()
        and str(item.get("dEven", "")) >= CANCEL_AUDIT_START_DATE
    ]
    candidate_days = sorted(
        candidate_days,
        key=lambda item: str(item.get("dEven", "")),
        reverse=True
    )[:CANCEL_AUDIT_DAYS_PER_SYMBOL]

    for daily_item in candidate_days:
        audit_date = str(daily_item.get("dEven"))
        daily_volume = _safe_number(daily_item.get("qTotTran5J"))
        daily_count = _safe_number(daily_item.get("zTotTran"))
        cancel_audit_summary["symbol_date_checks"] += 1
        try:
            detail_rows = get_trade_history(
                instrument_code, audit_date, mode="false"
            )
        except (requests.RequestException, ValueError, TypeError) as exc:
            print(
                "cancel_audit_trade_history_unavailable:",
                instrument_symbol, audit_date, repr(exc)
            )
            cancel_audit_summary["history_failures"] += 1
            continue

        cancel_audit_summary["history_successes"] += 1
        reconciliation = reconcile_trade_history(detail_rows, daily_volume)
        status_counts = {"valid": 0, "canceled": 0, "unknown": 0}
        status_volumes = {"valid": 0.0, "canceled": 0.0, "unknown": 0.0}
        raw_volume = 0.0
        ntran_values = []
        missing_cancel_field_rows = 0
        raw_cancel_values = {}

        # Keep raw-source metrics for audit, while using the shared production
        # reconciler for deduplication and trusted valid-volume calculations.
        for trade in detail_rows:
            cancel_value = trade.get("canceled")
            status = _classify_canceled(cancel_value)
            status_counts[status] += 1
            raw_cancel_values[str(cancel_value)] = (
                raw_cancel_values.get(str(cancel_value), 0) + 1
            )
            if "canceled" not in trade:
                missing_cancel_field_rows += 1

            volume_value = _safe_number(trade.get("qTitTran"))
            if volume_value is not None:
                raw_volume += volume_value
                status_volumes[status] += volume_value

            ntran_value = _safe_number(trade.get("nTran"))
            if ntran_value is not None:
                ntran_values.append(int(ntran_value))

        exact_duplicate_rows = reconciliation["exact_duplicate_rows"]
        exact_duplicate_volume = reconciliation["exact_duplicate_volume"]

        # For dates carrying canceled flags, compare the two documented
        # TradeHistory endpoint modes. This remains diagnostic: neither mode
        # is treated as authoritative until its output reconciles to daily data.
        if status_counts["canceled"] > 0:
            canceled_mode_audit = {
                "symbol": instrument_symbol,
                "date": audit_date,
                "false_mode_rows": len(detail_rows),
                "false_mode_canceled_rows": status_counts["canceled"],
                "false_mode_canceled_volume": status_volumes["canceled"],
                "true_mode_status": "UNAVAILABLE",
            }
            try:
                true_mode_url = (
                    "https://cdn.tsetmc.com/api/Trade/GetTradeHistory/"
                    f"{instrument_code}/{audit_date}/true"
                )
                true_mode_response = requests.get(
                    true_mode_url,
                    headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
                    timeout=(8, 20),
                )
                true_mode_response.raise_for_status()
                true_mode_payload = true_mode_response.json()
                true_mode_rows = true_mode_payload.get("tradeHistory", [])
                if not isinstance(true_mode_rows, list):
                    raise ValueError("true-mode tradeHistory is not a list")

                true_mode_canceled = [
                    item for item in true_mode_rows
                    if _classify_canceled(item.get("canceled")) == "canceled"
                ]
                canceled_mode_audit.update({
                    "true_mode_status": "OK",
                    "true_mode_rows": len(true_mode_rows),
                    "true_mode_canceled_rows": len(true_mode_canceled),
                    "true_mode_canceled_volume": sum(
                        _safe_number(item.get("qTitTran")) or 0
                        for item in true_mode_canceled
                    ),
                    "true_mode_canceled_samples": [
                        {
                            key: item.get(key)
                            for key in ("nTran", "hEven", "pTran", "qTitTran", "canceled")
                        }
                        for item in true_mode_canceled[:10]
                    ],
                })
            except (requests.RequestException, ValueError, TypeError) as exc:
                canceled_mode_audit["true_mode_error"] = repr(exc)

            canceled_mode_audit["false_mode_canceled_samples"] = [
                {
                    key: item.get(key)
                    for key in ("nTran", "hEven", "pTran", "qTitTran", "canceled")
                }
                for item in detail_rows
                if _classify_canceled(item.get("canceled")) == "canceled"
            ][:10]
            print("canceled_endpoint_mode_comparison:", canceled_mode_audit)
            time.sleep(0.1)

        # Inspect every repeated nTran group at field level. This is
        # diagnostic only: repeated nTran values are NOT deduplicated here.
        trades_by_ntran = {}
        for trade in detail_rows:
            ntran_value = _safe_number(trade.get("nTran"))
            if ntran_value is not None:
                trades_by_ntran.setdefault(int(ntran_value), []).append(trade)

        repeated_ntran_groups = []
        conflicting_ntran_groups = 0
        for ntran_value, group_rows in trades_by_ntran.items():
            if len(group_rows) < 2:
                continue

            all_keys = sorted(set().union(*(item.keys() for item in group_rows)))
            differing_fields = [
                key for key in all_keys
                if len({str(item.get(key, "<MISSING>")) for item in group_rows}) > 1
            ]
            exact_group_duplicate = len(differing_fields) == 0
            if not exact_group_duplicate:
                conflicting_ntran_groups += 1

            repeated_ntran_groups.append({
                "nTran": ntran_value,
                "rows": len(group_rows),
                "exact_full_row_copies": exact_group_duplicate,
                "differing_fields": differing_fields,
                "row_samples": [
                    {
                        key: item.get(key)
                        for key in (
                            "nTran", "dEven", "hEven", "insCode",
                            "pTran", "qTitTran", "canceled",
                            "iAnuTran", "iSensVarP", "pPbSeaCotJ",
                            "pPhSeaCotJ", "qTitNgJ", "xqVarPJDrPRf"
                        )
                        if key in item
                    }
                    for item in group_rows[:4]
                ],
            })

        print("repeated_nTran_group_detail:", {
            "symbol": instrument_symbol,
            "date": audit_date,
            "groups": repeated_ntran_groups,
        })

        unique_ntran = len(set(ntran_values))
        repeated_ntran_extra_rows = len(ntran_values) - unique_ntran
        volume_delta = (
            raw_volume - daily_volume
            if daily_volume is not None else None
        )

        if status_counts["canceled"] > 0:
            cancel_audit_summary["dates_with_canceled_rows"] += 1
        if status_counts["unknown"] > 0:
            cancel_audit_summary["dates_with_unknown_status_rows"] += 1
        if detail_rows and status_counts["canceled"] == len(detail_rows):
            cancel_audit_summary["dates_all_rows_flagged_canceled"] += 1
        if daily_volume == 0 and detail_rows:
            cancel_audit_summary["dates_with_zero_daily_volume_but_detail_rows"] += 1
        if volume_delta is not None and volume_delta > 1:
            cancel_audit_summary["dates_where_detail_volume_exceeds_daily"] += 1
        elif volume_delta is not None and volume_delta < -1:
            cancel_audit_summary["dates_where_daily_volume_exceeds_detail"] += 1

        result_item = {
            "symbol": instrument_symbol,
            "insCode": instrument_code,
            "date": audit_date,
            "daily_qTotTran5J": daily_volume,
            "daily_zTotTran": daily_count,
            "detail_rows": len(detail_rows),
            "detail_raw_volume": raw_volume,
            "detail_minus_daily_volume": volume_delta,
            "status_row_counts": status_counts,
            "status_volume_sums": status_volumes,
            "raw_canceled_field_values": raw_cancel_values,
            "rows_missing_canceled_field": missing_cancel_field_rows,
            "nTran_rows": len(ntran_values),
            "nTran_unique": unique_ntran,
            "nTran_repeated_extra_rows": repeated_ntran_extra_rows,
            "nTran_repeated_groups": len(repeated_ntran_groups),
            "nTran_groups_with_conflicting_fields": conflicting_ntran_groups,
            "exact_duplicate_full_rows": exact_duplicate_rows,
            "exact_duplicate_full_rows_volume": exact_duplicate_volume,
            "detail_volume_after_exact_duplicate_removal": raw_volume - exact_duplicate_volume,
            "deduplicated_valid_trade_volume": reconciliation["valid_volume"],
            "canceled_volume_excluded": reconciliation["canceled_volume"],
            "unknown_status_volume_quarantined": reconciliation["unknown_volume"],
            "unknown_status_rows": reconciliation["status_row_counts"]["unknown"],
            "reconciliation_status_complete": reconciliation["status_complete"],
            "valid_volume_minus_daily_volume": reconciliation["valid_volume_minus_daily"],
            "valid_volume_matches_daily": reconciliation["valid_volume_matches_daily"],
            "deduplicated_detail_minus_daily_volume": (
                raw_volume - exact_duplicate_volume - daily_volume
                if daily_volume is not None else None
            ),
            "daily_count_minus_detail_rows": (
                daily_count - len(detail_rows)
                if daily_count is not None else None
            ),
            "daily_count_minus_unique_nTran": (
                daily_count - unique_ntran
                if daily_count is not None else None
            ),
            "trade_history_fields": (
                sorted(detail_rows[0].keys()) if detail_rows else []
            ),
        }
        cancel_audit_results.append(result_item)
        print("multi_symbol_cancel_audit:", result_item)
        time.sleep(0.15)

print("multi_symbol_cancel_audit_summary:", cancel_audit_summary)
print(
    "Cancellation audit is diagnostic only. "
    "A canceled flag is treated as source evidence, not as independently "
    "verified exchange confirmation. Block instruments are not merged "
    "into regular-symbol totals in this audit."
)

history = get_daily_history(row["ins_code"], pause=0)

print("\nHistorical records:", len(history))

if history.empty:
    raise ValueError("Daily history is empty.")

history = prepare_history(history)
result = calculate_indicators(history)

print("Calculated records:", len(result))

columns = [
    "date", "close",
    "SMA_20", "SMA_50", "SMA_100", "SMA_200",
    "EMA_12", "EMA_26", "EMA_50",
    "RSI_14", "MACD", "MACD_SIGNAL", "MACD_HIST",
    "BB_UPPER", "BB_MIDDLE", "BB_LOWER",
    "TR", "ATR_14", "PLUS_DI_14", "MINUS_DI_14", "ADX_14",
    "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN",
    "ICHIMOKU_SENKOU_A", "ICHIMOKU_SENKOU_B",
    "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW",
    "ICHIMOKU_CHIKOU_LAG",
    "STOCH_K", "STOCH_D", "CCI_20",
    "OBV", "OBV_EMA_20", "MFI_14", "CMF_20",
    "SUPERTREND", "SUPERTREND_DIRECTION",
    "SAR", "SAR_DIRECTION", "WILLIAMS_R", "ROC_12",
    "FIB_HIGH_120", "FIB_LOW_120",
    "FIB_236", "FIB_382", "FIB_500", "FIB_618", "FIB_786",
    "DONCHIAN_UPPER_20", "DONCHIAN_LOWER_20",
    "DONCHIAN_MIDDLE_20"
]

latest = result.iloc[-1]

print("\n===== LATEST INDICATOR VALUES =====")
for col in columns:
    if col in result.columns:
        print(f"{col}: {latest[col]}")

print("\n===== LAST 5 RECORDS =====")
available_columns = [col for col in columns if col in result.columns]
print(result[available_columns].tail(5).to_string(index=False))

expected = [
    "SMA_20", "SMA_50", "SMA_100", "SMA_200",
    "EMA_12", "EMA_26", "EMA_50",
    "RSI_14", "MACD", "MACD_SIGNAL", "MACD_HIST",
    "BB_UPPER", "BB_MIDDLE", "BB_LOWER",
    "TR", "ATR_14", "PLUS_DI_14", "MINUS_DI_14", "ADX_14",
    "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN",
    "ICHIMOKU_SENKOU_A", "ICHIMOKU_SENKOU_B",
    "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW",
    "ICHIMOKU_CHIKOU_LAG",
    "STOCH_K", "STOCH_D", "CCI_20",
    "OBV", "OBV_EMA_20", "MFI_14", "CMF_20",
    "SUPERTREND", "SUPERTREND_DIRECTION",
    "SAR", "SAR_DIRECTION", "WILLIAMS_R", "ROC_12",
    "FIB_HIGH_120", "FIB_LOW_120",
    "FIB_236", "FIB_382", "FIB_500", "FIB_618", "FIB_786",
    "DONCHIAN_UPPER_20", "DONCHIAN_LOWER_20",
    "DONCHIAN_MIDDLE_20"
]

missing = [col for col in expected if col not in result.columns]
if missing:
    raise ValueError("Missing indicator columns: " + ", ".join(missing))

print("\n===== DATA INDICATOR CHECKS PASSED =====")
print("All expected indicator columns were created.")

test_ichimoku_no_lookahead()


def test_supertrend_reference():
    """Compare Supertrend output with a separately written reference loop."""

    count = 140
    x = np.arange(count, dtype=float)
    close = 100 + 0.18 * x + 5 * np.sin(x / 7)
    close[85:] -= np.arange(count - 85, dtype=float) * 0.42
    high = close + 1.8 + (x % 4) * 0.12
    low = close - 1.7 - (x % 5) * 0.10
    volume = 50000 + x * 250

    sample = pd.DataFrame({
        "close": close,
        "high": high,
        "low": low,
        "volume": volume
    })

    result = calculate_indicators(sample)

    previous_close = sample["close"].shift(1)
    true_range = pd.concat([
        sample["high"] - sample["low"],
        (sample["high"] - previous_close).abs(),
        (sample["low"] - previous_close).abs()
    ], axis=1).max(axis=1, skipna=False)

    reference_atr = np.full(count, np.nan)
    alpha = 1 / 14
    # pandas ewm(adjust=False) starts its recursive state at the first
    # non-NaN TR (index 1); min_periods=14 only controls when it is exposed.
    atr_state = np.nan
    valid_tr_count = 0
    for i in range(count):
        current_tr = true_range.iloc[i]
        if not np.isfinite(current_tr):
            continue
        if not np.isfinite(atr_state):
            atr_state = float(current_tr)
        else:
            atr_state = (
                atr_state * (1 - alpha) + float(current_tr) * alpha
            )
        valid_tr_count += 1
        if valid_tr_count >= 14:
            reference_atr[i] = atr_state

    midpoint = (sample["high"] + sample["low"]) / 2
    basic_upper = midpoint.to_numpy() + 3 * reference_atr
    basic_lower = midpoint.to_numpy() - 3 * reference_atr
    final_upper = np.full(count, np.nan)
    final_lower = np.full(count, np.nan)
    reference_line = np.full(count, np.nan)
    reference_direction = np.zeros(count, dtype=int)

    for i in range(count):
        if not np.isfinite(basic_upper[i]) or not np.isfinite(basic_lower[i]):
            continue

        if i == 0:
            final_upper[i] = basic_upper[i]
            final_lower[i] = basic_lower[i]
            continue

        prior_upper = final_upper[i - 1]
        prior_lower = final_lower[i - 1]
        prior_close = close[i - 1]

        final_upper[i] = (
            basic_upper[i]
            if not np.isfinite(prior_upper)
            or basic_upper[i] < prior_upper
            or prior_close > prior_upper
            else prior_upper
        )
        final_lower[i] = (
            basic_lower[i]
            if not np.isfinite(prior_lower)
            or basic_lower[i] > prior_lower
            or prior_close < prior_lower
            else prior_lower
        )

        if not np.isfinite(reference_line[i - 1]):
            if close[i] <= final_upper[i]:
                reference_line[i] = final_upper[i]
                reference_direction[i] = -1
            else:
                reference_line[i] = final_lower[i]
                reference_direction[i] = 1
        elif reference_direction[i - 1] == -1:
            if close[i] > final_upper[i]:
                reference_line[i] = final_lower[i]
                reference_direction[i] = 1
            else:
                reference_line[i] = final_upper[i]
                reference_direction[i] = -1
        else:
            if close[i] < final_lower[i]:
                reference_line[i] = final_upper[i]
                reference_direction[i] = -1
            else:
                reference_line[i] = final_lower[i]
                reference_direction[i] = 1

    actual_line = result["SUPERTREND"].to_numpy()
    actual_direction = result["SUPERTREND_DIRECTION"].to_numpy()

    if not np.allclose(actual_line, reference_line, equal_nan=True, rtol=1e-10, atol=1e-10):
        raise AssertionError("Supertrend line differs from reference calculation.")
    if not np.array_equal(actual_direction, reference_direction):
        raise AssertionError("Supertrend direction differs from reference calculation.")
    if not set(np.unique(actual_direction)).issubset({-1, 0, 1}):
        raise AssertionError("Supertrend contains an invalid direction value.")

    print("Supertrend reference calculation: PASSED")
    print("Supertrend direction validation: PASSED")


def test_sar_reference_and_invariants():
    """Compare Parabolic SAR with a separately written state-machine reference."""

    count = 160
    x = np.arange(count, dtype=float)
    close = np.concatenate([
        80 + 0.55 * x[:75] + 2 * np.sin(x[:75] / 5),
        80 + 0.55 * 74 - 0.62 * np.arange(1, 86)
        + 2 * np.sin(x[75:] / 5)
    ])
    high = close + 1.5 + (x % 3) * 0.1
    low = close - 1.4 - (x % 4) * 0.1
    volume = 80000 + x * 300

    sample = pd.DataFrame({
        "close": close,
        "high": high,
        "low": low,
        "volume": volume
    })

    result = calculate_indicators(sample)

    ref_sar = np.full(count, np.nan)
    ref_direction = np.zeros(count, dtype=int)
    valid = np.arange(count)

    step = 0.02
    max_step = 0.20
    first, second = int(valid[0]), int(valid[1])
    trend = 1 if close[second] >= close[first] else -1

    if trend == 1:
        current_sar = float(low[first])
        extreme = float(max(high[first], high[second]))
    else:
        current_sar = float(high[first])
        extreme = float(min(low[first], low[second]))

    acceleration = step
    ref_sar[second] = current_sar
    ref_direction[second] = trend
    prior_valid = [first, second]

    for i in valid[2:]:
        candidate = current_sar + acceleration * (extreme - current_sar)
        prior_two = prior_valid[-2:]

        if trend == 1:
            candidate = min([candidate] + [float(low[p]) for p in prior_two])
            if float(low[i]) < candidate:
                trend = -1
                current_sar = extreme
                extreme = float(low[i])
                acceleration = step
            else:
                current_sar = candidate
                if float(high[i]) > extreme:
                    extreme = float(high[i])
                    acceleration = min(acceleration + step, max_step)
        else:
            candidate = max([candidate] + [float(high[p]) for p in prior_two])
            if float(high[i]) > candidate:
                trend = 1
                current_sar = extreme
                extreme = float(high[i])
                acceleration = step
            else:
                current_sar = candidate
                if float(low[i]) < extreme:
                    extreme = float(low[i])
                    acceleration = min(acceleration + step, max_step)

        ref_sar[i] = current_sar
        ref_direction[i] = trend
        prior_valid.append(int(i))

    actual_sar = result["SAR"].to_numpy()
    actual_direction = result["SAR_DIRECTION"].to_numpy()

    if not np.allclose(actual_sar, ref_sar, equal_nan=True, rtol=1e-10, atol=1e-10):
        raise AssertionError("Parabolic SAR differs from reference calculation.")
    if not np.array_equal(actual_direction, ref_direction):
        raise AssertionError("Parabolic SAR direction differs from reference calculation.")

    valid_sar = np.isfinite(actual_sar)
    if not valid_sar.any():
        raise AssertionError("Parabolic SAR did not produce any valid values.")
    if not set(np.unique(actual_direction)).issubset({-1, 0, 1}):
        raise AssertionError("Parabolic SAR contains an invalid direction value.")
    if len(np.unique(actual_direction[valid_sar])) < 2:
        raise AssertionError("Synthetic SAR series did not exercise a trend reversal.")

    print("Parabolic SAR reference calculation: PASSED")
    print("Parabolic SAR direction and reversal checks: PASSED")



test_supertrend_reference()
test_sar_reference_and_invariants()
test_trade_history_reconciliation()
test_trade_history_transient_retry()

print("===== ALL TESTS FINISHED =====")
