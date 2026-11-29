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
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json"
}

def main():
    print("PRICE FIELD TEST")
    print("Time:", datetime.now())

    response = requests.get(
        URL, params=PARAMS, headers=HEADERS, timeout=40
    )
    print("HTTP status:", response.status_code)
    response.raise_for_status()

    data = response.json()
    rows = data.get("marketwatch", [])
    print("Rows received:", len(rows))

    targets = ["شستا", "خودرو", "فملی"]

    for row in rows:
        symbol = str(row.get("lva", "")).strip()

        if symbol in targets:
            print("--------------------------------")
            print("Symbol:", symbol)
            print("Name:", row.get("lvc"))

            for field in [
                "pc", "pcl", "pClosing", "pDrCotVal",
                "py", "pdv", "pmo", "pmd",
                "qTotTran5J", "zTotTran", "qTotCap",
                "qtj", "qtc", "ztd", "vc"
            ]:
                print(field, "=", row.get(field))

            print("RAW RECORD:", row)

    print("PRICE FIELD TEST COMPLETE")

if __name__ == "__main__":
    main()
