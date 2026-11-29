import requests
import pandas as pd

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
    print("KHUDRO TECHNICAL ANALYSIS")

    response = requests.get(
        URL, headers=HEADERS, timeout=40
    )
    response.raise_for_status()

    data = response.json()
    history = data.get("closingPriceDaily", [])

    if not history:
        raise RuntimeError("No history received.")

    df = pd.DataFrame(history)

    df = df[["dEven", "pClosing", "priceMax",
             "priceMin", "qTotTran5J"]].copy()

    df.columns = ["date", "close", "high", "low", "volume"]

    for col in ["close", "high", "low", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["date"] = df["date"].astype(str)

    df = df.dropna(subset=["close"])
    df = df[df["close"] > 0]
    df = df.drop_duplicates(subset=["date"])
    df = df.sort_values("date").reset_index(drop=True)

    df["SMA20"] = df["close"].rolling(20).mean()
    df["SMA50"] = df["close"].rolling(50).mean()

    delta = df["close"].diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/14, min_periods=14, adjust=False
    ).mean()

    avg_loss = loss.ewm(
        alpha=1/14, min_periods=14, adjust=False
    ).mean()

    rs = avg_gain / avg_loss
    df["RSI"] = 100 - (100 / (1 + rs))

    ema12 = df["close"].ewm(
        span=12, adjust=False
    ).mean()

    ema26 = df["close"].ewm(
        span=26, adjust=False
    ).mean()

    df["MACD"] = ema12 - ema26
    df["Signal"] = df["MACD"].ewm(
        span=9, adjust=False
    ).mean()

    latest = df.iloc[-1]

    print("Valid history records:", len(df))
    print("Latest date:", latest["date"])
    print("Closing price:", latest["close"])
    print("SMA20:", round(latest["SMA20"], 2))
    print("SMA50:", round(latest["SMA50"], 2))
    print("RSI:", round(latest["RSI"], 2))
    print("MACD:", round(latest["MACD"], 2))
    print("Signal:", round(latest["Signal"], 2))

    if latest["close"] > latest["SMA20"] > latest["SMA50"]:
        print("Trend: BULLISH")
    elif latest["close"] < latest["SMA20"] < latest["SMA50"]:
        print("Trend: BEARISH")
    else:
        print("Trend: NEUTRAL")

    if latest["RSI"] < 30:
        print("RSI status: OVERSOLD")
    elif latest["RSI"] > 70:
        print("RSI status: OVERBOUGHT")
    else:
        print("RSI status: NORMAL")

    if latest["MACD"] > latest["Signal"]:
        print("MACD status: BULLISH")
    else:
        print("MACD status: BEARISH")

    print("TECHNICAL ANALYSIS COMPLETED")

if __name__ == "__main__":
    main()
