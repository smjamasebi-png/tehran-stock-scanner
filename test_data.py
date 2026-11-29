
import requests
from datetime import datetime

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

data = response.json()
rows = data.get("closingPriceDaily", [])

print("===== DAILY HISTORY UPDATE TEST =====")
print("Records:", len(rows))

for row in rows[-5:]:
    print(
        "Date:", row.get("dEven"),
        "| Close:", row.get("pClosing"),
        "| Last:", row.get("pDrCotVal"),
        "| Volume:", row.get("qTotTran5J")
    )

print("Checked at:", datetime.utcnow().isoformat())
print("===== TEST FINISHED =====")


