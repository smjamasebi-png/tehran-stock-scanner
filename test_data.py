from data.market_data import get_market_watch, get_daily_history
from data.data_quality import prepare_history
from data.indicators import calculate_indicators

import numpy as np
import pandas as pd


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

history = get_daily_history(row["ins_code"], pause=0)

print("\\nHistorical records:", len(history))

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

print("\\n===== LATEST INDICATOR VALUES =====")
for col in columns:
    if col in result.columns:
        print(f"{col}: {latest[col]}")

print("\\n===== LAST 5 RECORDS =====")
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

print("\\n===== DATA INDICATOR CHECKS PASSED =====")
print("All expected indicator columns were created.")

test_ichimoku_no_lookahead()

print("===== ALL TESTS FINISHED =====")
