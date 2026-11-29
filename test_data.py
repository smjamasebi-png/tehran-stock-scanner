

from data.market_data import get_market_watch, get_daily_history
from data.data_quality import check_history, prepare_history

print("===== DATA QUALITY TEST =====")

market = get_market_watch()

row = market[
    market["symbol"].astype(str).str.strip() == "خودرو"
].iloc[0]

ins_code = row["ins_code"]

print("\nSYMBOL:", row["symbol"])
print("INS CODE:", ins_code)

history = get_daily_history(ins_code, pause=0)

print("\n1. ORIGINAL DATA")
print("Records:", len(history))

report = check_history(history)

print("\n2. QUALITY REPORT")

for key, value in report.items():
    print(key, ":", value)

clean_history = prepare_history(history)

print("\n3. PREPARED DATA")
print("Records:", len(clean_history))

if not clean_history.empty:
    print("Oldest date:", clean_history.iloc[0]["date"])
    print("Latest date:", clean_history.iloc[-1]["date"])

    print("\nLATEST 5 RECORDS")

    print(
        clean_history.tail(5).to_string(index=False)
    )

print("\n===== TEST FINISHED =====")



