import pandas as pd


def check_history(df):
    """Audit raw daily history without silently discarding suspicious rows."""

    report = {
        "valid": False,
        "records": 0,
        "latest_date": None,
        "invalid_dates": 0,
        "duplicate_dates": 0,
        "zero_volume_records": 0,
        "negative_volume_records": 0,
        "invalid_prices": 0,
        "invalid_ohlc": 0,
        "close_outside_range": 0,
        "close_outside_range_with_volume": 0,
        "close_outside_range_last_inside_range": 0,
        "last_outside_range": 0,
        "missing_last_records": 0,
        "nonzero_volume_records": 0,
        "warnings": []
    }

    if df is None or df.empty:
        report["warnings"].append("History is empty.")
        return report

    required = ["date", "close", "high", "low", "volume"]
    missing = [col for col in required if col not in df.columns]
    if missing:
        report["warnings"].append("Missing columns: " + ", ".join(missing))
        return report

    columns = required + (["last"] if "last" in df.columns else [])
    data = df[columns].copy()
    if "last" not in data.columns:
        data["last"] = float("nan")
    for col in columns:
        data[col] = pd.to_numeric(data[col], errors="coerce")

    report["records"] = len(data)
    report["invalid_dates"] = int(
        (data["date"].isna() | (data["date"] <= 0)).sum()
    )

    dated = data.loc[data["date"].notna() & (data["date"] > 0), "date"]
    report["duplicate_dates"] = int(dated.duplicated().sum())
    if not dated.empty:
        report["latest_date"] = int(dated.max())

    report["zero_volume_records"] = int((data["volume"] == 0).sum())
    report["negative_volume_records"] = int((data["volume"] < 0).sum())

    # Closing price and the daily high/low define the technical OHLC record.
    # TSETMC pDrCotVal (last trade) can be zero when no last-trade quote is
    # published; that must not force the scanner to discard a valid close.
    price_cols = ["close", "high", "low"]
    invalid_prices = (
        data[price_cols].isna().any(axis=1)
        | (data[price_cols] <= 0).any(axis=1)
    )
    report["invalid_prices"] = int(invalid_prices.sum())
    missing_last = data["last"].isna() | (data["last"] <= 0)
    report["missing_last_records"] = int(missing_last.sum())

    invalid_ohlc = data["high"] < data["low"]
    report["invalid_ohlc"] = int(invalid_ohlc.sum())

    close_outside = (
        (data["close"] < data["low"])
        | (data["close"] > data["high"])
    )
    report["close_outside_range"] = int(close_outside.sum())
    nonzero_volume = data["volume"] > 0
    last_available = ~missing_last
    last_inside = data["last"].between(data["low"], data["high"], inclusive="both")
    report["last_outside_range"] = int((last_available & ~last_inside).sum())
    report["nonzero_volume_records"] = int(nonzero_volume.sum())
    report["close_outside_range_with_volume"] = int((close_outside & nonzero_volume).sum())
    report["close_outside_range_last_inside_range"] = int(
        (close_outside & nonzero_volume & last_inside).sum()
    )
    warning_map = [
        ("invalid_dates", "Invalid or missing dates found."),
        ("duplicate_dates", "Duplicate dates found."),
        ("zero_volume_records", "Records with zero volume found; may include suspended sessions."),
        ("negative_volume_records", "Negative volume records found."),
        ("invalid_prices", "Missing, non-numeric, or non-positive close/high/low prices found."),
        ("missing_last_records", "Last-trade quote is missing or zero; closing-price analysis can still proceed."),
        ("invalid_ohlc", "Inconsistent high/low values found."),
        ("close_outside_range", "Official closing price outside intraday high-low range; retained as a diagnostic.")
    ]
    for key, message in warning_map:
        if report[key] > 0:
            report["warnings"].append(message)

    report["valid"] = (
        report["invalid_dates"] == 0
        and report["duplicate_dates"] == 0
        and report["negative_volume_records"] == 0
        and report["invalid_prices"] == 0
        and report["invalid_ohlc"] == 0
        # close_outside_range remains a diagnostic only: pClosing is the
        # official close and is not guaranteed to be an intraday trade price.
    )
    return report


def prepare_history(df):
    """Sort and prepare valid-date history for technical analysis."""

    if df is None or df.empty:
        return pd.DataFrame()

    data = df.copy()
    data["date"] = pd.to_numeric(data["date"], errors="coerce")
    data = data.dropna(subset=["date"])
    data = data[data["date"] > 0]
    data = data.sort_values("date")
    data = data.drop_duplicates(subset=["date"], keep="last")
    return data.reset_index(drop=True)
