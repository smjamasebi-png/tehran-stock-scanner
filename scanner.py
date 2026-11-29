
import requests
from datetime import datetime

URL = "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch"

PARAMS = {
    "market": 0,
    "industrialGroup": "",
    **{f"paperTypes[{i}]": i + 1 for i in range(9)},
    "showTraded": "false",
    "withBestLimits": "false",
    "hEven": 0,
    "RefID": 0
}

HEADERS = {
    "User-Agent": "Mozilla/5.0",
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

    targets = ["شستا", "خودرو", "فملی"]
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
        print("Last price:", row.get("pf"))
        print("Closing price:", row.get("pcl"))
        print("Previous price:", row.get("py"))
        print("Daily low:", row.get("pmn"))
        print("Daily high:", row.get("pmx"))
        print("Volume:", row.get("qtj"))
        print("Value:", row.get("qtc"))
        print("Trades:", row.get("vc"))

    print("SUCCESS: Scan completed.")

if __name__ == "__main__":
    main()
