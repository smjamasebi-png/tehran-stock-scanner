
from data.market_data import get_market_watch, get_daily_history

print("===== OHLC INVESTIGATION =====")

market = get_market_watch()

row = market[
    market["symbol"].astype(str).str.strip() == "خودرو"
].iloc[0]

history = get_daily_history(
    row["ins_code"],
    pause=0
)

bad = history[
    (history["high"] < history["low"]) |
    (history["high"] < history["close"]) |
    (history["low"] > history["close"])
].copy()

print("Total bad records:", len(bad))

print("\nFIRST 20 INVALID RECORDS:")

print(
    bad.head(20).to_string(index=False)
)

print("\nLATEST 10 INVALID RECORDS:")

print(
    bad.tail(10).to_string(index=False)
)

print("\n===== INVESTIGATION FINISHED =====")
