
import requests
import pandas as pd
import time

BASE_URL = "https://cdn.tsetmc.com/api"

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json"
}


def get_market_watch():
    """دریافت فهرست نمادهای بازار"""

    url = f"{BASE_URL}/ClosingPrice/GetMarketWatch"

    response = requests.get(
        url,
        headers=HEADERS,
        timeout=30
    )
    response.raise_for_status()

    data = response.json()
    rows = data.get("marketwatch", [])

    if not rows:
        raise ValueError("فهرست بازار خالی است.")

    df = pd.DataFrame(rows)

    required = ["insCode", "lva", "lvc", "pcl", "pf", "py",
                "pmn", "pmx", "qtj", "qtc", "vc"]

    for col in required:
        if col not in df.columns:
            df[col] = 0

    df = df[required].copy()

    df = df.rename(columns={
        "insCode": "ins_code",
        "lva": "symbol",
        "lvc": "name",
        "pcl": "close",
        "pf": "last",
        "py": "previous_close",
        "pmn": "low",
        "pmx": "high",
        "qtj": "volume",
        "qtc": "value",
        "vc": "trades"
    })

    numeric_cols = [
        "close", "last", "previous_close",
        "low", "high", "volume", "value", "trades"
    ]

    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    df = df[
        (df["ins_code"].notna()) &
        (df["close"] > 0)
    ].copy()

    df["symbol"] = df["symbol"].astype(str).str.strip()

    return df.reset_index(drop=True)


def get_daily_history(ins_code, pause=0.2, preserve_invalid=False):
    """دریافت و پاک‌سازی سابقه قیمت روزانه یک نماد"""

    url = (
        f"{BASE_URL}/ClosingPrice/"
        f"GetClosingPriceDailyList/{ins_code}/0"
    )

    response = requests.get(
        url,
        headers=HEADERS,
        timeout=30
    )
    response.raise_for_status()

    data = response.json()
    rows = data.get("closingPriceDaily", [])

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)

    required = [
        "dEven", "pClosing", "pDrCotVal",
        "priceMax", "priceMin", "qTotTran5J"
    ]

    for col in required:
        if col not in df.columns:
            df[col] = 0

    df = df[required].copy()

    df = df.rename(columns={
        "dEven": "date",
        "pClosing": "close",
        "pDrCotVal": "last",
        "priceMax": "high",
        "priceMin": "low",
        "qTotTran5J": "volume"
    })

    numeric_cols = ["close", "last", "high", "low", "volume"]

    for col in numeric_cols:
        converted = pd.to_numeric(df[col], errors="coerce")
        # Audit mode keeps missing/non-numeric values as NaN so they remain
        # distinguishable from genuine zero values. Normal mode is unchanged.
        df[col] = converted if preserve_invalid else converted.fillna(0)

    df["date"] = pd.to_numeric(df["date"], errors="coerce")

    # Keep the unfiltered response when running data-quality audits.
    # The default path retains the historical behavior for existing callers.
    if not preserve_invalid:
        df = df[
            (df["date"] > 0) &
            (df["close"] > 0) &
            (df["high"] > 0) &
            (df["low"] > 0) &
            (df["volume"] > 0)
        ].copy()

    df = df.sort_values("date", na_position="last").reset_index(drop=True)

    if pause:
        time.sleep(pause)

    return df
