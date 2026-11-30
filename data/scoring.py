"""Transparent rule-based technical scoring for Tehran Stock Exchange symbols.

The scorer consumes the output of data.indicators.calculate_indicators().
It does not fetch data, alter indicator calculations, or make trade decisions.
"""
from __future__ import annotations

import math
import pandas as pd


RULES = (
    ("close_above_sma20", 8, "قیمت بالاتر از میانگین ۲۰ روزه"),
    ("sma20_above_sma50", 8, "میانگین ۲۰ روزه بالاتر از ۵۰ روزه"),
    ("ema12_above_ema26", 7, "روند کوتاه‌مدت EMA مثبت"),
    ("macd_hist_positive", 8, "هیستوگرام MACD مثبت"),
    ("rsi_healthy", 8, "RSI در محدوده سالم ۵۰ تا ۶۸"),
    ("above_ichimoku_cloud", 12, "قیمت بالاتر از ابر ایچیموکو"),
    ("tenkan_above_kijun", 8, "تنکان‌سن بالاتر از کیجون‌سن"),
    ("supertrend_bullish", 12, "جهت سوپرترند صعودی"),
    ("sar_bullish", 8, "جهت پارابولیک SAR صعودی"),
    ("adx_trend_confirmed", 8, "قدرت روند با ADX و DI تأیید شده"),
    ("volume_expansion", 8, "حجم بیشتر از میانگین ۲۰ روزه"),
    ("close_above_kijun", 5, "قیمت بالاتر از کیجون‌سن"),
)
MAX_SCORE = sum(weight for _, weight, _ in RULES)


def _number(value):
    """Return a finite float or None for missing/invalid indicator values."""
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def score_latest_signal(indicators: pd.DataFrame, excluded_rules=None) -> dict:
    """Score the latest row of an indicator-enriched OHLCV DataFrame.

    Returns a normalized 0..100 score, raw earned/available points, a label,
    and the rule explanations. Missing indicator values are excluded from
    the denominator rather than treated as bearish.
    """
    if indicators is None or indicators.empty:
        return {
            "ready": False, "score": None, "points": 0,
            "available_points": 0, "max_points": MAX_SCORE,
            "rating": "insufficient_data", "reasons": [],
            "unavailable": [name for name, _, _ in RULES],
        }

    row = indicators.iloc[-1]
    values = {key: _number(row.get(key)) for key in (
        "close", "SMA_20", "SMA_50", "EMA_12", "EMA_26",
        "MACD_HIST", "RSI_14", "ICHIMOKU_CLOUD_A_NOW",
        "ICHIMOKU_CLOUD_B_NOW", "ICHIMOKU_TENKAN",
        "ICHIMOKU_KIJUN", "SUPERTREND_DIRECTION", "SAR_DIRECTION",
        "ADX_14", "PLUS_DI_14", "MINUS_DI_14", "volume",
        "VOLUME_SMA_20",
    )}

    checks = {
        "close_above_sma20": (("close", "SMA_20"), lambda x: x[0] > x[1]),
        "sma20_above_sma50": (("SMA_20", "SMA_50"), lambda x: x[0] > x[1]),
        "ema12_above_ema26": (("EMA_12", "EMA_26"), lambda x: x[0] > x[1]),
        "macd_hist_positive": (("MACD_HIST",), lambda x: x[0] > 0),
        "rsi_healthy": (("RSI_14",), lambda x: 50 <= x[0] <= 68),
        "above_ichimoku_cloud": (
            ("close", "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW"),
            lambda x: x[0] > max(x[1], x[2]),
        ),
        "tenkan_above_kijun": (
            ("ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN"),
            lambda x: x[0] > x[1],
        ),
        "supertrend_bullish": (
            ("SUPERTREND_DIRECTION",), lambda x: x[0] == 1
        ),
        "sar_bullish": (("SAR_DIRECTION",), lambda x: x[0] == 1),
        "adx_trend_confirmed": (
            ("ADX_14", "PLUS_DI_14", "MINUS_DI_14"),
            lambda x: x[0] >= 20 and x[1] > x[2],
        ),
        "volume_expansion": (
            ("volume", "VOLUME_SMA_20"),
            lambda x: x[0] >= 1.2 * x[1] and x[1] > 0,
        ),
        "close_above_kijun": (
            ("close", "ICHIMOKU_KIJUN"), lambda x: x[0] > x[1]
        ),
    }

    points = 0
    available = 0
    reasons = []
    unavailable = []
    excluded_rules = set(excluded_rules or ())
    for rule_name, weight, description in RULES:
        if rule_name in excluded_rules:
            unavailable.append(rule_name)
            continue
        columns, predicate = checks[rule_name]
        operands = [values[column] for column in columns]
        if any(value is None for value in operands):
            unavailable.append(rule_name)
            continue
        available += weight
        if predicate(operands):
            points += weight
            reasons.append(description)

    ready = available >= 60
    normalized = round(points / available * 100, 2) if ready else None
    if not ready:
        rating = "insufficient_data"
    elif normalized >= 75:
        rating = "strong"
    elif normalized >= 60:
        rating = "watch"
    else:
        rating = "weak"

    return {
        "ready": ready,
        "score": normalized,
        "points": points,
        "available_points": available,
        "max_points": MAX_SCORE,
        "rating": rating,
        "reasons": reasons,
        "unavailable": unavailable,
    }


def add_volume_average(indicators: pd.DataFrame) -> pd.DataFrame:
    """Add the 20-session volume baseline required by the scoring rules."""
    if indicators is None:
        return pd.DataFrame()
    result = indicators.copy()
    if "volume" not in result.columns:
        raise ValueError("Missing required column: volume")
    result["VOLUME_SMA_20"] = pd.to_numeric(
        result["volume"], errors="coerce"
    ).rolling(20, min_periods=20).mean()
    return result
