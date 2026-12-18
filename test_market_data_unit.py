from data.market_data import get_market_watch, get_daily_history, get_trade_history, get_current_trade_history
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
        "data.market_data._get_marketwatch_session",
        return_value=fake_session,
    ), patch("data.market_data.time.sleep") as mocked_sleep:
        rows = get_trade_history("12345", "20261129", mode="false")

    assert fake_session.get.call_args.kwargs["timeout"] == (8, 20)

    if fake_session.get.call_count != 2:
        raise AssertionError("Transient 502 response was not retried exactly once.")
    if rows != [{"nTran": 1}]:
        raise AssertionError(f"Unexpected trade-history retry result: {rows!r}")
    if not mocked_sleep.called:
        raise AssertionError("Retry backoff was not applied.")
    print("Trade-history transient HTTP retry: PASSED")



def test_current_trade_endpoint_returns_identity_checked_rows():
    """Fetch current-session trade rows from the dedicated GetTrade endpoint."""
    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"trade": [{
                "insCode": "12345", "dEven": 20261208,
                "nTran": 1, "qTitTran": 100, "canceled": False,
            }]}

    fake_session = type("FakeSession", (), {})()
    fake_session.get = Mock(return_value=FakeResponse())
    with patch("data.market_data._get_http_session", return_value=fake_session):
        rows = get_current_trade_history("12345")

    assert len(rows) == 1
    assert rows[0]["dEven"] == 20261208
    assert "/Trade/GetTrade/12345" in fake_session.get.call_args.args[0]


def test_current_trade_endpoint_rejects_identity_mismatch():
    """Never accept current trade rows for a different instrument code."""
    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"trade": [{"insCode": "99999", "dEven": 20261208}]}

    fake_session = type("FakeSession", (), {})()
    fake_session.get = Mock(return_value=FakeResponse())
    with patch("data.market_data._get_http_session", return_value=fake_session):
        try:
            get_current_trade_history("12345")
        except ValueError as exc:
            assert "identity mismatch" in str(exc)
        else:
            raise AssertionError("Mismatched current-trade instrument identity was accepted")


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






def test_instrument_info_retries_one_transient_read_timeout():
    """Recover one transient InstrumentInfo read timeout without weakening identity checks."""
    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"instrumentInfo": {"insCode": "12345", "cgrValCot": "F3"}}

    transient = requests.ConnectionError(
        "HTTPSConnectionPool: ReadTimeoutError: HTTPSConnection read timed out"
    )
    with patch("data.market_data._http_get", side_effect=[transient, FakeResponse()]) as mocked_get, \
         patch("data.market_data.time.sleep") as mocked_sleep:
        from data.market_data import get_instrument_info
        result = get_instrument_info("12345")

    assert result["insCode"] == "12345"
    assert result["cgrValCot"] == "F3"
    assert mocked_get.call_count == 2
    assert mocked_get.call_args_list[0].args[0] == mocked_get.call_args_list[1].args[0]
    mocked_sleep.assert_called_once_with(1.0)


def test_instrument_info_does_not_retry_non_read_timeout():
    """DNS/other connection failures must fail promptly rather than multiplying load."""
    from data.market_data import get_instrument_info
    with patch(
        "data.market_data._http_get",
        side_effect=requests.ConnectionError("Name or service not known"),
    ) as mocked_get, patch("data.market_data.time.sleep") as mocked_sleep:
        try:
            get_instrument_info("12345")
        except requests.ConnectionError:
            pass
        else:
            raise AssertionError("Non-read-timeout connection failure was not propagated.")
    assert mocked_get.call_count == 1
    mocked_sleep.assert_not_called()


def test_market_watch_retries_one_transient_read_timeout_before_failover():
    """Retry one stalled large MarketWatch response on the same CDN."""
    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"marketwatch": [{
                "insCode": "9001", "lva": "نماد_آزمایشی", "lvc": "نماد آزمایشی",
                "pcl": 1000, "pf": 1000, "py": 990,
                "pmn": 980, "pmx": 1010, "qtj": 10000,
                "qtc": 10000000, "vc": 100, "yVal": 300,
            }]}

    transient = requests.ConnectionError(
        "HTTPSConnectionPool: ReadTimeoutError: HTTPSConnection read timed out"
    )
    with patch("data.market_data._http_get", side_effect=[transient, FakeResponse()]) as mocked_get, \
         patch("data.market_data.time.sleep") as mocked_sleep:
        result = get_market_watch()

    assert len(result) == 1
    assert result.iloc[0]["ins_code"] == "9001"
    assert result.iloc[0]["marketwatch_source"] == "cdn.tsetmc.com"
    assert mocked_get.call_count == 2
    assert mocked_get.call_args_list[0].args[0] == mocked_get.call_args_list[1].args[0]
    mocked_sleep.assert_called_once_with(1.0)


def test_market_watch_retries_connect_timeout_once_without_nested_retries():
    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"marketwatch": [{
                "insCode": "9002", "lva": "نماد_اتصال", "lvc": "نماد اتصال",
                "pcl": 1000, "pf": 1000, "py": 990,
                "pmn": 980, "pmx": 1010, "qtj": 10000,
                "qtc": 10000000, "vc": 100, "yVal": 300,
            }]}

    with patch(
        "data.market_data._http_get",
        side_effect=[requests.ConnectTimeout("connect timed out"), FakeResponse()],
    ) as mocked_get, patch("data.market_data.time.sleep") as mocked_sleep:
        result = get_market_watch()

    assert len(result) == 1
    assert result.iloc[0]["ins_code"] == "9002"
    assert mocked_get.call_count == 2
    assert all(call.kwargs.get("no_retry") is True for call in mocked_get.call_args_list)
    mocked_sleep.assert_called_once_with(1.0)


def test_market_watch_does_not_retry_dns_failure_on_same_host():
    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"marketwatch": [{
                "insCode": "9003", "lva": "نماد_DNS", "lvc": "نماد DNS",
                "pcl": 1000, "pf": 1000, "py": 990,
                "pmn": 980, "pmx": 1010, "qtj": 10000,
                "qtc": 10000000, "vc": 100, "yVal": 300,
            }]}

    with patch(
        "data.market_data._http_get",
        side_effect=[requests.ConnectionError("Name or service not known"), FakeResponse()],
    ) as mocked_get:
        result = get_market_watch()

    assert len(result) == 1
    assert result.iloc[0]["marketwatch_source"] == "cdn10.tsetmc.com"
    assert mocked_get.call_count == 2
    assert mocked_get.call_args_list[0].kwargs.get("no_retry") is True


def test_market_watch_retries_one_bounded_full_failover_cycle():
    """Retry both TSETMC hosts once after a transient outage, then succeed."""
    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"marketwatch": [{
                "insCode": "9004", "lva": "نماد_بازیابی", "lvc": "نماد بازیابی",
                "pcl": 1000, "pf": 1000, "py": 990,
                "pmn": 980, "pmx": 1010, "qtj": 10000,
                "qtc": 10000000, "vc": 100, "yVal": 300,
            }]}

    failures = [
        requests.ConnectTimeout("primary connect timeout 1"),
        requests.ConnectTimeout("primary connect timeout 2"),
        requests.ConnectionError("mirror DNS resolution failed"),
        FakeResponse(),
    ]
    with patch("data.market_data._http_get", side_effect=failures) as mocked_get, \
         patch("data.market_data.time.sleep") as mocked_sleep:
        result = get_market_watch()

    assert len(result) == 1
    assert result.iloc[0]["ins_code"] == "9004"
    assert result.iloc[0]["marketwatch_source"] == "cdn.tsetmc.com"
    assert mocked_get.call_count == 4
    urls = [call.args[0] for call in mocked_get.call_args_list]
    assert "cdn.tsetmc.com" in urls[0]
    assert "cdn.tsetmc.com" in urls[1]
    assert "cdn10.tsetmc.com" in urls[2]
    assert "cdn.tsetmc.com" in urls[3]
    assert all(call.kwargs.get("no_retry") is True for call in mocked_get.call_args_list)
    assert [call.args[0] for call in mocked_sleep.call_args_list] == [1.0, 5.0]


def test_market_watch_filters_common_stocks_only():
    """Only TSETMC yVal=300 common stocks enter the stock screener."""
    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload
        def raise_for_status(self):
            return None
        def json(self):
            return self._payload

    rows = []
    for code, symbol, kind in [
        ("1001", "فولاد", 300),
        ("1002", "حق‌تقدم", 301),
        ("1003", "حق‌تقدم تسهیلات", 302),
        ("1004", "واحد سرمایه‌گذاری", 303),
    ]:
        rows.append({
            "insCode": code, "lva": symbol, "lvc": symbol,
            "pcl": 1000, "pf": 1000, "py": 990,
            "pmn": 980, "pmx": 1010, "qtj": 10000,
            "qtc": 10000000, "vc": 100, "yVal": kind,
            "flow": 1, "csv": "27", "cgrValCot": "N1",
        })

    with patch(
        "data.market_data._get_marketwatch_session",
        return_value=type("FakeSession", (), {"get": Mock(return_value=FakeResponse({"marketwatch": rows}))})(),
    ):
        result = get_market_watch()

    if result["ins_code"].astype(str).tolist() != ["1001"]:
        raise AssertionError(
            "Screener did not restrict market-watch rows to yVal=300: "
            + repr(result[["ins_code", "yVal"]].to_dict("records"))
        )
    if int(result.iloc[0]["yVal"]) != 300:
        raise AssertionError("Instrument type metadata was not preserved.")

    with patch(
        "data.market_data._get_marketwatch_session",
        return_value=type("FakeSession", (), {"get": Mock(return_value=FakeResponse({"marketwatch": rows}))})(),
    ):
        all_types = get_market_watch(instrument_types=None)
    if set(all_types["yVal"].astype(int).tolist()) != {300, 301, 302, 303}:
        raise AssertionError("All-instrument mode did not preserve all three universes.")

    with patch(
        "data.market_data._get_marketwatch_session",
        return_value=type("FakeSession", (), {"get": Mock(return_value=FakeResponse({"marketwatch": rows}))})(),
    ):
        selected = get_market_watch(instrument_types=(301, 303))
    if set(selected["yVal"].astype(int).tolist()) != {301, 303}:
        raise AssertionError("Explicit multi-universe selection failed.")

    print("Market-watch default common-stock universe: PASSED")
    print("Market-watch all-instrument preservation: PASSED")
    print("Market-watch explicit multi-universe selection: PASSED")


def test_market_watch_keeps_instruments_with_incomplete_snapshot_prices():
    """A zero/missing Market Watch quote must not hide a symbol with daily history."""
    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"marketwatch": [{
                "insCode": "2001", "lva": "نماد_ناقص", "lvc": "نماد ناقص",
                "pcl": 0, "pf": 0, "py": 1000,
                "pmn": 0, "pmx": 0, "qtj": 0, "qtc": 0, "vc": 0,
                "yVal": 300,
            }]}

    with patch(
        "data.market_data._get_marketwatch_session",
        return_value=type("FakeSession", (), {"get": Mock(return_value=FakeResponse())})(),
    ):
        result = get_market_watch()
    assert len(result) == 1
    assert result.iloc[0]["ins_code"] == "2001"
    assert result.iloc[0]["close"] == 0
    assert result.iloc[0]["marketwatch_price_status"] == "incomplete_use_daily_history"


def test_market_watch_fails_closed_without_type_metadata():
    """Never silently rank mixed instruments when yVal is missing."""
    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"marketwatch": [{
                "insCode": "1001", "lva": "نماد", "lvc": "نماد",
                "pcl": 1000, "pf": 1000, "py": 990,
                "pmn": 980, "pmx": 1010, "qtj": 10000,
                "qtc": 10000000, "vc": 100,
            }]}

    with patch(
        "data.market_data._get_marketwatch_session",
        return_value=type("FakeSession", (), {"get": Mock(return_value=FakeResponse())})(),
    ):
        try:
            get_market_watch()
        except ValueError as exc:
            if "yVal" not in str(exc):
                raise
        else:
            raise AssertionError(
                "Missing yVal metadata should stop the scan rather than mix instruments."
            )
    print("Missing instrument-type metadata fail-closed check: PASSED")


def test_market_watch_maps_open_close_and_last_correctly():
    """pf is opening price; pDrCotVal is last; pcl is closing price."""
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"marketwatch": [{
                "insCode": "3001", "lva": "نماد_قیمت", "lvc": "نماد قیمت",
                "pcl": 1100, "pf": 1080, "pDrCotVal": 1110, "py": 1070,
                "pmn": 1060, "pmx": 1120, "qtj": 25000,
                "qtc": 27000000, "vc": 90, "yVal": 300,
            }]}

    class FakeSession:
        def get(self, url, params=None, timeout=None):
            captured.update({"url": url, "params": params, "timeout": timeout})
            return FakeResponse()

    with patch("data.market_data._get_marketwatch_session", return_value=FakeSession()):
        result = get_market_watch(instrument_types=None)

    row = result.iloc[0]
    assert row["close"] == 1100
    assert row["open_price"] == 1080
    assert row["last"] == 1110
    assert row["previous_close"] == 1070
    assert captured["params"]["market"] == 0
    assert captured["params"]["paperTypes[0]"] == 1
    assert captured["params"]["paperTypes[8]"] == 9
    assert captured["timeout"] == (5, 12)


def test_market_watch_uses_cdn10_mirror_after_primary_network_failure():
    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"marketwatch": [{
                "insCode": "3002", "lva": "نماد_آینه", "lvc": "نماد آینه",
                "pcl": 2100, "pf": 2080, "pDrCotVal": 2110, "py": 2070,
                "pmn": 2060, "pmx": 2120, "qtj": 35000,
                "qtc": 74000000, "vc": 120, "yVal": 300,
            }]}

    with patch(
        "data.market_data._http_get",
        side_effect=[requests.Timeout("primary CDN TLS handshake timed out"), FakeResponse()],
    ) as mocked:
        result = get_market_watch(instrument_types=None)

    assert len(result) == 1
    assert result.iloc[0]["symbol"] == "نماد_آینه"
    assert result.iloc[0]["marketwatch_source"] == "cdn10.tsetmc.com"
    assert mocked.call_count == 2
    assert mocked.call_args_list[1].args[0].startswith("https://cdn10.tsetmc.com/api/")


def test_daily_history_retries_transient_read_timeout():
    """A single stalled daily-history response is retried once."""
    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"closingPriceDaily": []}

    with patch(
        "data.market_data._http_get",
        side_effect=[requests.Timeout("simulated CDN read timeout"), FakeResponse()],
    ) as mocked, patch("data.market_data.time.sleep") as mocked_sleep:
        result = get_daily_history("12345", pause=0, retries=1)

    assert result.empty
    assert mocked.call_count == 2
    assert mocked_sleep.call_count == 1
    assert all(call.kwargs.get("no_retry") is True for call in mocked.call_args_list)
    assert all(call.kwargs.get("timeout") == (5, 12) for call in mocked.call_args_list)
    print("Daily-history transient timeout retry with bounded adapter policy: PASSED")


test_data_quality_audit()
test_ichimoku_no_lookahead()
test_supertrend_reference()
test_sar_reference_and_invariants()
test_trade_history_reconciliation()
test_trade_history_transient_retry()
test_daily_history_retries_transient_read_timeout()
test_market_watch_filters_common_stocks_only()
test_market_watch_maps_open_close_and_last_correctly()
test_market_watch_uses_cdn10_mirror_after_primary_network_failure()
test_market_watch_keeps_instruments_with_incomplete_snapshot_prices()
test_market_watch_fails_closed_without_type_metadata()
print("===== ALL DETERMINISTIC MARKET-DATA TESTS PASSED =====")
