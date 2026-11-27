import requests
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
