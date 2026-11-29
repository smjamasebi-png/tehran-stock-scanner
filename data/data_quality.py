
import pandas as pd


def check_history(df):
    """
    بررسی کیفیت سابقه روزانه قیمت یک نماد
    """

    report = {
        "valid": False,
        "records": 0,
        "latest_date": None,
        "duplicate_dates": 0,
        "zero_volume_records": 0,
        "invalid_prices": 0,
        "invalid_ohlc": 0,
        "warnings": []
    }

    if df is None or df.empty:
        report["warnings"].append("History is empty.")
        return report

    required = [
        "date", "close", "last",
        "high", "low", "volume"
    ]

    missing = [
        col for col in required
        if col not in df.columns
    ]

    if missing:
        report["warnings"].append(
            "Missing columns: " + ", ".join(missing)
        )
        return report

    data = df[required].copy()

    for col in required:
        data[col] = pd.to_numeric(
            data[col], errors="coerce"
        )

    report["records"] = len(data)

    report["duplicate_dates"] = int(
        data["date"].duplicated().sum()
    )

    report["zero_volume_records"] = int(
        (data["volume"] <= 0).sum()
    )

    invalid_prices = (
        (data["close"] <= 0) |
        (data["last"] <= 0) |
        (data["high"] <= 0) |
        (data["low"] <= 0) |
        data[["close", "last", "high", "low"]].isna().any(axis=1)
    )

    report["invalid_prices"] = int(
        invalid_prices.sum()
    )

    invalid_ohlc = (
        (data["high"] < data["low"]) |
        (data["high"] < data["close"]) |
        (data["low"] > data["close"])
    )

    report["invalid_ohlc"] = int(
        invalid_ohlc.sum()
    )

    valid_dates = data["date"].dropna()

    if not valid_dates.empty:
        report["latest_date"] = int(
            valid_dates.max()
        )

    if report["duplicate_dates"] > 0:
        report["warnings"].append(
            "Duplicate dates found."
        )

    if report["zero_volume_records"] > 0:
        report["warnings"].append(
            "Records with zero volume found."
        )

    if report["invalid_prices"] > 0:
        report["warnings"].append(
            "Invalid price records found."
        )

    if report["invalid_ohlc"] > 0:
        report["warnings"].append(
            "Invalid OHLC records found."
        )

    report["valid"] = (
        report["invalid_prices"] == 0
        and report["invalid_ohlc"] == 0
        and report["duplicate_dates"] == 0
    )

    return report


def prepare_history(df):
    """
    مرتب‌سازی و آماده‌سازی داده برای تحلیل
    """

    if df is None or df.empty:
        return pd.DataFrame()

    data = df.copy()

    data["date"] = pd.to_numeric(
        data["date"], errors="coerce"
    )

    data = data.dropna(
        subset=["date"]
    )

    data = data.sort_values(
        "date"
    )

    data = data.drop_duplicates(
        subset=["date"],
        keep="last"
    )

    data = data.reset_index(drop=True)

    return data
