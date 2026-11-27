import requests
from datetime import datetime

URL = "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch"

PARAMS = {
    "market": 0,
    "paperTypes[0]": 1,
    "paperTypes[1]": 2,
    "paperTypes[2]": 3,
    "paperTypes[3]": 4,
    "paperTypes[4]": 5,
    "paperTypes[5]": 6,
    "paperTypes[6]": 7,
    "paperTypes[7]": 8,
    "paperTypes[8]": 9,
    "withBestLimits": "false",
    "hEven": 0,
    "RefID": 0
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
    "Accept": "application/json"
}

def main():
    print("Tehran Stock Scanner")
    print("Time:", datetime.now())

    try:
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

        if rows:
            print("SUCCESS: Market data received.")
            print("Sample:", rows[0])
        else:
            print("No market data received.")
            print("Response:", str(data)[:1000])

    except Exception as error:
        print("ERROR:", repr(error))
        raise

if __name__ == "__main__":
    main() requests
import pandas as pd
import numpy as np
from datetime import datetime

print("=" * 45)
print("TEHRAN STOCK MARKET SCANNER")
print("Tehran:", datetime.now().strftime("%Y-%m-%d %H:%M"))
print("=" * 45)

def get_market_data():
    url = "https://cdn.tsetmc.com/api/ClosingPrice/GetAllClosingPrice"
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        data = response.json()
        rows = data.get("closingPrice", [])
        if not rows:
            rows = data.get("closingPrices", [])
        return pd.DataFrame(rows)
    except Exception as error:
        print("Market data error:", error)
        return pd.DataFrame()

def main():
    market = get_market_data()

    if market.empty:
        print("No market data received.")
        return

    print("Rows received:", len(market))
    print("Data columns:", list(market.columns))
    print("Initial data received successfully.")
    print("Full technical ranking will be added after")
    print("verifying the market data fields.")

if __name__ == "__main__":
    main()
