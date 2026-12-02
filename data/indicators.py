import math

import numpy as np
import pandas as pd


def calculate_indicators(df):
    """
    Calculate technical indicators for Tehran stock market.
    Required columns: close, high, low, volume.
    """

    if df is None or df.empty:
        return pd.DataFrame()

    data = df.copy()

    required = ["close", "high", "low", "volume"]
    for col in required:
        if col not in data.columns:
            raise ValueError(f"Missing required column: {col}")
        data[col] = pd.to_numeric(data[col], errors="coerce")

    close = data["close"]
    high = data["high"].copy()
    low = data["low"].copy()
    volume = data["volume"].clip(lower=0)

    # Clean invalid daily ranges without changing original columns.
    if "last" in data.columns:
        last = pd.to_numeric(data["last"], errors="coerce")
        invalid = (high < low) | (high < last) | (low > last)
    else:
        invalid = high < low
    high = high.mask(invalid)
    low = low.mask(invalid)

    # Moving averages
    for period in (20, 50, 100, 200):
        data[f"SMA_{period}"] = close.rolling(period).mean()
    for period in (12, 26, 50):
        data[f"EMA_{period}"] = close.ewm(span=period, adjust=False).mean()

    # RSI (Wilder smoothing)
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    avg_loss = loss.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    data["RSI_14"] = 100 - 100 / (1 + rs)
    # Avoid pandas masked scalar writes here: repeated full-market runs
    # showed a native crash inside pandas' np_can_hold_element during these
    # writes. Apply the masks to a detached float array, then assign once.
    rsi_values = data["RSI_14"].to_numpy(dtype=float, copy=True)
    avg_loss_values = avg_loss.to_numpy(dtype=float, copy=False)
    avg_gain_values = avg_gain.to_numpy(dtype=float, copy=False)
    rsi_values[(avg_loss_values == 0) & (avg_gain_values > 0)] = 100.0
    rsi_values[(avg_loss_values == 0) & (avg_gain_values == 0)] = 50.0
    data["RSI_14"] = rsi_values

    # MACD
    data["MACD"] = data["EMA_12"] - data["EMA_26"]
    data["MACD_SIGNAL"] = data["MACD"].ewm(span=9, adjust=False).mean()
    data["MACD_HIST"] = data["MACD"] - data["MACD_SIGNAL"]

    # Bollinger Bands
    bb_mid = close.rolling(20).mean()
    bb_std = close.rolling(20).std()
    data["BB_MIDDLE"] = bb_mid
    data["BB_UPPER"] = bb_mid + 2 * bb_std
    data["BB_LOWER"] = bb_mid - 2 * bb_std

    # True Range and ATR
    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1
    ).max(axis=1, skipna=False)
    data["TR"] = tr
    atr = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    data["ATR_14"] = atr

    # ADX / Directional Movement
    up_move = high.diff()
    down_move = -low.diff()
    valid_range = high.notna() & low.notna()
    plus_dm = pd.Series(
        np.where((up_move > down_move) & (up_move > 0), up_move, 0.0),
        index=data.index
    ).where(valid_range)
    minus_dm = pd.Series(
        np.where((down_move > up_move) & (down_move > 0), down_move, 0.0),
        index=data.index
    ).where(valid_range)
    plus_smoothed = plus_dm.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    minus_smoothed = minus_dm.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    data["PLUS_DI_14"] = 100 * plus_smoothed / atr.replace(0, np.nan)
    data["MINUS_DI_14"] = 100 * minus_smoothed / atr.replace(0, np.nan)
    di_sum = data["PLUS_DI_14"] + data["MINUS_DI_14"]
    dx = 100 * (data["PLUS_DI_14"] - data["MINUS_DI_14"]).abs() / di_sum.replace(0, np.nan)
    data["ADX_14"] = dx.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()

    # Ichimoku:
    # Shifted Senkou columns are for chart plotting.
    # NOW columns are aligned to the current calculation date and are
    # the appropriate cloud values for same-row screening/backtesting.
    tenkan = (high.rolling(9).max() + low.rolling(9).min()) / 2
    kijun = (high.rolling(26).max() + low.rolling(26).min()) / 2
    span_a_now = (tenkan + kijun) / 2
    span_b_now = (high.rolling(52).max() + low.rolling(52).min()) / 2

    data["ICHIMOKU_TENKAN"] = tenkan
    data["ICHIMOKU_KIJUN"] = kijun
    data["ICHIMOKU_SENKOU_A"] = span_a_now.shift(26)
    data["ICHIMOKU_SENKOU_B"] = span_b_now.shift(26)
    data["ICHIMOKU_CLOUD_A_NOW"] = span_a_now
    data["ICHIMOKU_CLOUD_B_NOW"] = span_b_now
    data["ICHIMOKU_CHIKOU_LAG"] = close.shift(26)

    # Stochastic
    lowest14 = low.rolling(14).min()
    highest14 = high.rolling(14).max()
    stoch_range = (highest14 - lowest14).replace(0, np.nan)
    data["STOCH_K"] = 100 * (close - lowest14) / stoch_range
    data["STOCH_D"] = data["STOCH_K"].rolling(3).mean()

    # CCI
    typical = (high + low + close) / 3
    typical_mean = typical.rolling(20).mean()
    mean_deviation = typical.rolling(20).apply(
        lambda x: np.mean(np.abs(x - np.mean(x))), raw=True
    )
    data["CCI_20"] = (
        (typical - typical_mean) /
        (0.015 * mean_deviation.replace(0, np.nan))
    )

    # OBV
    direction = np.sign(close.diff()).fillna(0)
    data["OBV"] = (direction * volume).cumsum()
    data["OBV_EMA_20"] = data["OBV"].ewm(span=20, adjust=False).mean()

    # Money Flow Index
    raw_flow = typical * volume
    typical_change = typical.diff()
    positive_flow = raw_flow.where(typical_change > 0, 0)
    negative_flow = raw_flow.where(typical_change < 0, 0)
    positive_sum = positive_flow.rolling(14).sum()
    negative_sum = negative_flow.rolling(14).sum()
    money_ratio = positive_sum / negative_sum.replace(0, np.nan)
    data["MFI_14"] = 100 - 100 / (1 + money_ratio)
    # Use NumPy masks rather than pandas .loc writes for the same
    # native-cast stability reason documented in the RSI block above.
    mfi_values = data["MFI_14"].to_numpy(dtype=float, copy=True)
    negative_values = negative_sum.to_numpy(dtype=float, copy=False)
    positive_values = positive_sum.to_numpy(dtype=float, copy=False)
    mfi_values[(negative_values == 0) & (positive_values > 0)] = 100.0
    mfi_values[(negative_values == 0) & (positive_values == 0)] = 50.0
    data["MFI_14"] = mfi_values

    # Chaikin Money Flow
    price_range = (high - low).replace(0, np.nan)
    mf_multiplier = ((close - low) - (high - close)) / price_range
    mf_volume = mf_multiplier * volume
    data["CMF_20"] = (
        mf_volume.rolling(20).sum() /
        volume.rolling(20).sum().replace(0, np.nan)
    )

    # Anchored VWAP: re-anchor at the lowest low in the trailing 60 sessions.
    # Use NumPy arrays and prefix sums: repeated pandas Series.iloc slicing in
    # this hot loop coincided with native crashes in full-market runs.
    low_values = low.to_numpy(dtype=float, copy=True)
    typical_values = typical.to_numpy(dtype=float, copy=True)
    volume_values = volume.to_numpy(dtype=float, copy=True)
    flow_values = typical_values * volume_values
    flow_values = np.where(np.isfinite(flow_values), flow_values, 0.0)
    safe_volume_values = np.where(np.isfinite(volume_values), volume_values, 0.0)
    flow_prefix = np.concatenate(([0.0], np.cumsum(flow_values, dtype=float)))
    volume_prefix = np.concatenate(([0.0], np.cumsum(safe_volume_values, dtype=float)))
    avwap_values = np.full(len(data), np.nan, dtype=float)

    for i in range(len(data)):
        start = max(0, i - 59)
        valid_lows = [
            (pos, float(low_values[pos]))
            for pos in range(start, i + 1)
            if np.isfinite(low_values[pos])
        ]
        if not valid_lows:
            continue
        anchor_pos, _ = min(valid_lows, key=lambda item: item[1])
        pv = flow_prefix[i + 1] - flow_prefix[anchor_pos]
        vv = volume_prefix[i + 1] - volume_prefix[anchor_pos]
        if vv > 0:
            avwap_values[i] = pv / vv

    data["ANCHORED_VWAP_60L"] = pd.Series(avwap_values, index=data.index)

    # Accumulation/Distribution line and its 20-session EMA.
    ad_multiplier = (((close - low) - (high - close)) /
                     (high - low).replace(0, np.nan)).fillna(0)
    data["AD_LINE"] = (ad_multiplier * volume).cumsum()
    data["AD_LINE_EMA_20"] = data["AD_LINE"].ewm(span=20, adjust=False).mean()

    # Relative volume; no forward data and no zero-volume substitution.
    data["RELATIVE_VOLUME_20"] = (
        volume / volume.rolling(20, min_periods=20).mean().replace(0, np.nan)
    )

    # Bollinger Band width and Keltner squeeze.
    data["BB_WIDTH"] = (
        (data["BB_UPPER"] - data["BB_LOWER"]) /
        bb_mid.replace(0, np.nan)
    )
    keltner_mid = close.ewm(span=20, adjust=False).mean()
    data["KELTNER_UPPER"] = keltner_mid + 1.5 * atr
    data["KELTNER_LOWER"] = keltner_mid - 1.5 * atr
    data["BB_KC_SQUEEZE"] = (
        (data["BB_UPPER"] < data["KELTNER_UPPER"]) &
        (data["BB_LOWER"] > data["KELTNER_LOWER"])
    ).astype("boolean")
    data["BB_WIDTH_PERCENTILE_120"] = data["BB_WIDTH"].rolling(
        120, min_periods=40
    ).rank(pct=True)

    # Pullback quality: proximity to EMA20 in ATR units, in an established
    # positive short/medium trend. This is a graded setup descriptor, not a buy.
    ema20 = close.ewm(span=20, adjust=False).mean()
    distance_atr = (close - ema20).abs() / atr.replace(0, np.nan)
    proximity = (1 - distance_atr / 2.0).clip(0, 1)
    trend_context = ((close > ema20).astype(float) +
                     (ema20 > ema20.shift(5)).astype(float)) / 2
    data["PULLBACK_QUALITY"] = proximity * trend_context

    # Mid-price baseline for Supertrend's ATR bands.
    midpoint = (high + low) / 2

    # Supertrend (ATR multiplier = 3).
    # Use detached NumPy arrays for all stateful writes. Repeated pandas
    # scalar .iloc assignments in this hot path can enter pandas' native
    # np_can_hold_element cast path; a full-market run previously segfaulted
    # there. Preserve the same recurrence while assigning each result once.
    close_values = close.to_numpy(dtype=float, copy=True)
    high_values = high.to_numpy(dtype=float, copy=True)
    low_values = low.to_numpy(dtype=float, copy=True)
    basic_upper_values = (midpoint + 3 * atr).to_numpy(dtype=float, copy=True)
    basic_lower_values = (midpoint - 3 * atr).to_numpy(dtype=float, copy=True)

    final_upper_values = basic_upper_values.copy()
    final_lower_values = basic_lower_values.copy()
    for i in range(1, len(data)):
        if not np.isfinite(basic_upper_values[i]) or not np.isfinite(basic_lower_values[i]):
            final_upper_values[i] = np.nan
            final_lower_values[i] = np.nan
            continue
        prev_upper = final_upper_values[i - 1]
        prev_lower = final_lower_values[i - 1]
        if (not np.isfinite(prev_upper)
                or basic_upper_values[i] < prev_upper
                or close_values[i - 1] > prev_upper):
            final_upper_values[i] = basic_upper_values[i]
        else:
            final_upper_values[i] = prev_upper
        if (not np.isfinite(prev_lower)
                or basic_lower_values[i] > prev_lower
                or close_values[i - 1] < prev_lower):
            final_lower_values[i] = basic_lower_values[i]
        else:
            final_lower_values[i] = prev_lower

    supertrend_values = np.full(len(data), np.nan, dtype=float)
    st_direction_values = np.zeros(len(data), dtype=np.int64)
    for i in range(1, len(data)):
        upper = final_upper_values[i]
        lower = final_lower_values[i]
        if not np.isfinite(upper) or not np.isfinite(lower):
            continue
        previous_supertrend = supertrend_values[i - 1]
        previous_direction = st_direction_values[i - 1]
        if not np.isfinite(previous_supertrend):
            if close_values[i] <= upper:
                supertrend_values[i] = upper
                st_direction_values[i] = -1
            else:
                supertrend_values[i] = lower
                st_direction_values[i] = 1
        elif previous_direction == -1:
            if close_values[i] > upper:
                supertrend_values[i] = lower
                st_direction_values[i] = 1
            else:
                supertrend_values[i] = upper
                st_direction_values[i] = -1
        else:
            if close_values[i] < lower:
                supertrend_values[i] = upper
                st_direction_values[i] = -1
            else:
                supertrend_values[i] = lower
                st_direction_values[i] = 1
    data["SUPERTREND"] = pd.Series(supertrend_values, index=data.index)
    data["SUPERTREND_DIRECTION"] = pd.Series(st_direction_values, index=data.index)

    # Parabolic SAR: continue state across invalid bars. Keep recurrence state
    # and outputs in NumPy arrays; never mutate pandas Series one scalar at a time.
    sar_values = np.full(len(data), np.nan, dtype=float)
    sar_direction_values = np.zeros(len(data), dtype=np.int64)
    valid_positions = np.flatnonzero(
        np.isfinite(high_values)
        & np.isfinite(low_values)
        & np.isfinite(close_values)
        & (high_values > 0)
        & (low_values > 0)
    )

    step = 0.02
    max_step = 0.20

    if len(valid_positions) >= 2:
        first_pos = int(valid_positions[0])
        second_pos = int(valid_positions[1])
        trend = 1 if close_values[second_pos] >= close_values[first_pos] else -1

        if trend == 1:
            current_sar = float(low_values[first_pos])
            extreme_point = float(max(high_values[first_pos], high_values[second_pos]))
        else:
            current_sar = float(high_values[first_pos])
            extreme_point = float(min(low_values[first_pos], low_values[second_pos]))

        acceleration = step
        sar_values[second_pos] = current_sar
        sar_direction_values[second_pos] = trend
        previous_valid_positions = [first_pos, second_pos]

        for pos_value in valid_positions[2:]:
            i = int(pos_value)
            candidate = current_sar + acceleration * (extreme_point - current_sar)
            prior_positions = previous_valid_positions[-2:]

            if trend == 1:
                candidate = min(
                    [candidate] + [float(low_values[p]) for p in prior_positions]
                )
                if float(low_values[i]) < candidate:
                    trend = -1
                    current_sar = extreme_point
                    extreme_point = float(low_values[i])
                    acceleration = step
                else:
                    current_sar = candidate
                    if float(high_values[i]) > extreme_point:
                        extreme_point = float(high_values[i])
                        acceleration = min(acceleration + step, max_step)
            else:
                candidate = max(
                    [candidate] + [float(high_values[p]) for p in prior_positions]
                )
                if float(high_values[i]) > candidate:
                    trend = 1
                    current_sar = extreme_point
                    extreme_point = float(high_values[i])
                    acceleration = step
                else:
                    current_sar = candidate
                    if float(low_values[i]) < extreme_point:
                        extreme_point = float(low_values[i])
                        acceleration = min(acceleration + step, max_step)

            sar_values[i] = current_sar
            sar_direction_values[i] = trend
            previous_valid_positions.append(i)

    data["SAR"] = pd.Series(sar_values, index=data.index)
    data["SAR_DIRECTION"] = pd.Series(sar_direction_values, index=data.index)

    # Williams %R
    highest14 = high.rolling(14).max()
    lowest14 = low.rolling(14).min()
    data["WILLIAMS_R"] = (
        -100 * (highest14 - close) /
        (highest14 - lowest14).replace(0, np.nan)
    )

    # Rate of Change
    data["ROC_12"] = (close / close.shift(12) - 1) * 100

    # Fibonacci retracement levels over rolling 120 sessions
    fib_high = high.rolling(120).max()
    fib_low = low.rolling(120).min()
    fib_range = fib_high - fib_low
    data["FIB_HIGH_120"] = fib_high
    data["FIB_LOW_120"] = fib_low
    for level, label in [
        (0.236, "236"),
        (0.382, "382"),
        (0.500, "500"),
        (0.618, "618"),
        (0.786, "786"),
    ]:
        data[f"FIB_{label}"] = fib_high - level * fib_range

    # Donchian Channel; excludes current session to avoid look-ahead
    data["DONCHIAN_UPPER_20"] = high.shift(1).rolling(20).max()
    data["DONCHIAN_LOWER_20"] = low.shift(1).rolling(20).min()
    data["DONCHIAN_MIDDLE_20"] = (
        data["DONCHIAN_UPPER_20"] + data["DONCHIAN_LOWER_20"]
    ) / 2

    # Failed upside breakout: price trades above the prior 20-session
    # ceiling intraday but fails to close above it. This is a warning flag.
    prior_ceiling = data["DONCHIAN_UPPER_20"]
    data["FAILED_UPSIDE_BREAKOUT"] = (
        (high > prior_ceiling) & (close <= prior_ceiling)
    ).astype("boolean")
    data["CONFIRMED_UPSIDE_BREAKOUT"] = (
        close > prior_ceiling
    ).astype("boolean")

    # Avoid DataFrame.replace here: on the full-market run its pandas
    # BlockManager.apply path coincided with a native segmentation fault.
    # Clean only actual scalar infinities, column-by-column, without invoking
    # a frame-wide pandas replace/reduction operation.
    for column in data.columns:
        values = data[column].to_numpy(copy=True)
        changed = False
        for position, value in enumerate(values):
            try:
                is_infinite = math.isinf(value)
            except (TypeError, ValueError, OverflowError):
                is_infinite = False
            if is_infinite:
                values[position] = np.nan
                changed = True
        if changed:
            data[column] = values
    return data
