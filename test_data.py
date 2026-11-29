
import requests
from data.market_data import get_market_watch, get_daily_history

print("===== TSETMC DATA CHECK =====")

market = get_market_watch()

row = market[
    market["symbol"].astype(str).str.strip() == "خودرو"
].iloc[0]

ins_code = row["ins_code"]

print("\n1. MARKET WATCH")
print("Symbol:", row["symbol"])
print("Code:", ins_code)
print("Close:", row["close"])
print("Last:", row["last"])
print("Volume:", row["volume"])

print("\n2. DAILY HISTORY")

history = get_daily_history(ins_code, pause=0)

if not history.empty:
    latest = history.iloc[-1]

    print("Latest date:", latest["date"])
    print("Close:", latest["close"])
    print("Last:", latest["last"])
    print("Volume:", latest["volume"])
else:
    print("Daily history is empty.")

print("\n3. RAW MARKET WATCH DATA")

url = "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch"

response = requests.get(
    url,
    headers={"User-Agent": "Mozilla/5.0"},
    timeout=30
)

response.raise_for_status()

rows = response.json().get("marketwatch", [])

raw = next(
    r for r in rows
    if str(r.get("lva", "")).strip() == "خودرو"
)

for key, value in raw.items():
    print(key, "=", value)

print("\n===== TEST FINISHED =====")

