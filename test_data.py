

from data.market_data import get_market_watch, get_daily_history

print("===== FINAL OHLC CHECK =====")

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
    (history["high"] < history["last"]) |
    (history["low"] > history["last"])
]

print("Invalid records:", len(bad))

if not bad.empty:
    print("\nINVALID RECORD DETAILS:")
    print(bad.to_string(index=False))

print("\n===== TEST FINISHED =====")


