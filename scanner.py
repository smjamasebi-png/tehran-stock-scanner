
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
        URL,
        params=PARAMS,
        headers=HEADERS,
        timeout=40
    )

    print("HTTP status:", response.status_code)
    response.raise_for_status()

    data = response.json()
    rows = data.get("marketwatch", [])

    print("Rows received:", len(rows))

    if not rows:
        print("No market data received.")
        print("Response:", str(data)[:1000])
        raise RuntimeError("Market data is empty.")

    print("SUCCESS: Market data received.")
    print("First record:", rows[0])

if __name__ == "__main__":
    main()
