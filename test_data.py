
import requests
from datetime import datetime, timezone

url = (
    "https://cdn.tsetmc.com/api/ClosingPrice/"
    "GetClosingPriceDailyList/65883838195688438/0"
)

response = requests.get(
    url,
    headers={"User-Agent": "Mozilla/5.0"},
    timeout=30
)

response.raise_for_status()

rows = response.json().get("closingPriceDaily", [])

print("===== DAILY HISTORY UPDATE TEST =====")
print("Total records:", len(rows))

print("\nFIRST 10 RECORDS:")
for row in rows[:10]:
    print(
        "Date:", row.get("dEven"),
        "| Close:", row.get("pClosing"),
        "| Last:", row.get("pDrCotVal"),
        "| Volume:", row.get("qTotTran5J")
    )

print("\nLATEST DATE:")
dates = [
    int(row["dEven"])
    for row in rows
    if row.get("dEven")
]

print(max(dates) if dates else "No valid date")

print(
    "\nChecked at:",
    datetime.now(timezone.utc).isoformat()
)

print("===== TEST FINISHED =====")



