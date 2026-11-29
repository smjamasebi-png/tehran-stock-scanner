import requests

INS_CODE = "65883838195688438"

URL = (
    "https://cdn.tsetmc.com/api/ClosingPrice/"
    f"GetClosingPriceDailyList/{INS_CODE}/0"
)

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json"
}

def main():
    print("DAILY HISTORY TEST - KHUDRO")

    response = requests.get(
        URL,
        headers=HEADERS,
        timeout=40
    )

    print("HTTP status:", response.status_code)
    response.raise_for_status()

    data = response.json()
    history = data.get("closingPriceDaily", [])

    print("History records:", len(history))

    if not history:
        raise RuntimeError("No daily history received.")

    print("LATEST 10 DAYS:")

    for row in history[:10]:
        print(
            "Date:", row.get("dEven"),
            "| Close:", row.get("pClosing"),
            "| Last:", row.get("pDrCotVal"),
            "| High:", row.get("priceMax"),
            "| Low:", row.get("priceMin"),
            "| Volume:", row.get("qTotTran5J")
        )

    print("HISTORY TEST SUCCESS")

if __name__ == "__main__":
    main()
