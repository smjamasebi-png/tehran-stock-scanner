from data.market_data import get_market_watch, get_daily_history
from data.data_quality import prepare_history
from data.indicators import calculate_indicators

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
    "RSI_14", "MACD", "ATR_14", "ADX_14",
    "ICHIMOKU_TENKAN", "STOCH_K", "CCI_20",
    "OBV", "MFI_14", "CMF_20", "SUPERTREND",
    "SAR", "WILLIAMS_R", "ROC_12",
    "FIB_618", "DONCHIAN_UPPER_20"
]

missing = [col for col in expected if col not in result.columns]
if missing:
    raise ValueError("Missing indicator columns: " + ", ".join(missing))

print("\n===== BASIC CHECKS PASSED =====")
print("All expected indicator columns were created.")
print("===== TEST FINISHED =====")
