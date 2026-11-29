
import numpy as np
import pandas as pd


def calculate_indicators(df):
    """
    Calculate core technical indicators for Tehran stock market.
    Input must contain:
    date, close, last, high, low, volume
    """

    if df is None or df.empty:
        return pd.DataFrame()

    data = df.copy()

    required = [
        "close", "high", "low", "volume"
    ]

    for col in required:
        if col not in data.columns:
            raise ValueError(
                f"Missing required column: {col}"
            )

        data[col] = pd.to_numeric(
            data[col], errors="coerce"
        )

    close = data["close"]
    high = data["high"].copy()
    low = data["low"].copy()

    # Moving averages
    data["SMA_20"] = close.rolling(20).mean()
    data["SMA_50"] = close.rolling(50).mean()
    data["SMA_100"] = close.rolling(100).mean()
    data["SMA_200"] = close.rolling(200).mean()

    data["EMA_12"] = close.ewm(
        span=12, adjust=False
    ).mean()

    data["EMA_26"] = close.ewm(
        span=26, adjust=False
    ).mean()

    data["EMA_50"] = close.ewm(
        span=50, adjust=False
    ).mean()

    # RSI - Wilder smoothing
    delta = close.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    avg_loss = loss.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)

    data["RSI_14"] = 100 - (
        100 / (1 + rs)
    )

    data.loc[
        (avg_loss == 0) & (avg_gain > 0),
        "RSI_14"
    ] = 100

    data.loc[
        (avg_loss == 0) & (avg_gain == 0),
        "RSI_14"
    ] = 50

    # MACD
    data["MACD"] = (
        data["EMA_12"] - data["EMA_26"]
    )

    data["MACD_SIGNAL"] = data["MACD"].ewm(
        span=9,
        adjust=False
    ).mean()

    data["MACD_HIST"] = (
        data["MACD"] - data["MACD_SIGNAL"]
    )

    # Bollinger Bands
    middle = close.rolling(20).mean()
    std = close.rolling(20).std()

    data["BB_MIDDLE"] = middle
    data["BB_UPPER"] = middle + (2 * std)
    data["BB_LOWER"] = middle - (2 * std)

    # Clean invalid daily high/low values.
    # Keep original values in the input columns.
    if "last" in data.columns:
        last = pd.to_numeric(
            data["last"], errors="coerce"
        )

        invalid_range = (
            (high < low) |
            (high < last) |
            (low > last)
        )

        high = high.mask(invalid_range)
        low = low.mask(invalid_range)

    # True Range
    previous_close = close.shift(1)

    tr_components = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs()
        ],
        axis=1
    )

    true_range = tr_components.max(
        axis=1,
        skipna=False
    )

    data["TR"] = true_range

    # ATR - Wilder smoothing
    data["ATR_14"] = true_range.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    # ADX - Directional Movement
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = pd.Series(
        np.where(
            (up_move > down_move) & (up_move > 0),
            up_move,
            0.0
        ),
        index=data.index
    )

    minus_dm = pd.Series(
        np.where(
            (down_move > up_move) & (down_move > 0),
            down_move,
            0.0
        ),
        index=data.index
    )

    plus_dm = plus_dm.where(
        high.notna() & low.notna()
    )

    minus_dm = minus_dm.where(
        high.notna() & low.notna()
    )

    atr_for_adx = true_range.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    plus_smoothed = plus_dm.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    minus_smoothed = minus_dm.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    data["PLUS_DI_14"] = (
        100 * plus_smoothed / atr_for_adx
    )

    data["MINUS_DI_14"] = (
        100 * minus_smoothed / atr_for_adx
    )

    di_sum = (
        data["PLUS_DI_14"] +
        data["MINUS_DI_14"]
    )

    dx = (
        100 *
        (data["PLUS_DI_14"] - data["MINUS_DI_14"]).abs()
        / di_sum.replace(0, np.nan)
    )

    data["ADX_14"] = dx.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    return data
