
from data.market_data import get_market_watch, get_daily_history
from data.data_quality import prepare_history
from data.indicators import calculate_indicators

print("===== TECHNICAL INDICATORS TEST =====")

# Get market data
market = get_market_watch()

row = market[
    market["symbol"].astype(str).str.strip() == "خودرو"
].iloc[0]

print("Symbol:", row["symbol"])
print("Code:", row["ins_code"])

# Get daily history
history = get_daily_history(
    row["ins_code"],
    pause=0
)

print("\nHistorical records:", len(history))

# Prepare history
history = prepare_history(history)

# Calculate indicators
result = calculate_indicators(history)

print("\nCalculated records:", len(result))

# Display latest indicator values
latest = result.iloc[-1]

columns = [
    "date",
    "close",
    "SMA_20",
    "SMA_50",
    "SMA_100",
    "SMA_200",
    "EMA_12",
    "EMA_26",
    "EMA_50",
    "RSI_14",
    "MACD",
    "MACD_SIGNAL",
    "MACD_HIST",
    "BB_UPPER",
    "BB_MIDDLE",
    "BB_LOWER",
    "ATR_14",
    "PLUS_DI_14",
    "MINUS_DI_14",
    "ADX_14"
]

print("\nLATEST INDICATOR VALUES")

for col in columns:
    if col in result.columns:
        print(col, ":", latest[col])

print("\n===== LAST 5 RECORDS =====")

print(
    result[columns].tail(5).to_string(index=False)
)

print("\n===== TEST FINISHED =====")
