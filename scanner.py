
import requests
from datetime import datetime

URL = "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch"

PARAMS = {
    "market": 0,
    "industrialGroup": "",
    "paperTypes[0]": 1,
    "paperTypes[1]": 2,
    "paperTypes[2]": 3,
    "paperTypes[3]": 4,
    "paperTypes[4]": 5,
    "paperTypes[5]": 6,
    "paperTypes[6]": 7,
    "paperTypes[7]": 8,
    "paperTypes[8]": 9,
    "showTraded": "false",
    "withBestLimits": "false",
    "hEven": 0,
    "RefID": 0
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
    "Accept": "application/json"
}

def main():
    print("TEHRAN STOCK SCANNER")
    print("Time:", datetime.now())

    response = requests.get(
        URL, params=PARAMS, headers=HEADERS, timeout=40
    )
    print("HTTP status:", response.status_code)
    response.raise_for_status()

    data = response.json()
    rows = data.get("marketwatch", [])

    print("Rows received:", len(rows))

    if not rows:
        raise RuntimeError("Market data is empty.")

    targets = ["فملی", "شستا", "خودرو"]
    found = []

    for row in rows:
        symbol = str(row.get("lva", "")).strip()
        if symbol in targets:
            found.append(row)

    print("TARGET STOCKS FOUND:", len(found))

    for row in found:
        print("--------------------------------")
        print("Symbol:", row.get("lva"))
        print("Name:", row.get("lvc"))
        print("Last price:", row.get("pDrCotVal"))
        print("Closing price:", row.get("pClosing"))
        print("Previous price:", row.get("py"))
        print("Volume:", row.get("qTotTran5J"))
        print("Value:", row.get("qTotCap"))

    if not found:
        print("Target symbols not found.")
        print("Sample records:")
        for row in rows[:10]:
            print(row.get("lva"), "-", row.get("lvc"))

    print("SUCCESS: Scan completed.")

if __name__ == "__main__":
    main()

