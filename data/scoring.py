"""Grouped, correlation-aware technical scoring for Tehran market symbols.

Correlated indicators are combined inside evidence families instead of each
receiving an independent full-weight vote. Missing data is omitted from the
available denominator; diagnostics expose family coverage and components.
"""
from __future__ import annotations

import math
import pandas as pd


# Family weights sum to 100. Indicators within a family share that family's
# weight, preventing several variants of the same trend signal from dominating.
FAMILY_WEIGHTS = {
    "trend": 40,
    "momentum": 25,
    "participation": 15,
    "trend_strength": 20,
}

COMPONENT_DESCRIPTIONS = {
    "close_above_sma20": "قیمت بالاتر از میانگین ۲۰ روزه",
    "sma20_above_sma50": "میانگین ۲۰ روزه بالاتر از ۵۰ روزه",
    "ema12_above_ema26": "روند کوتاه‌مدت EMA مثبت",
    "ichimoku_bullish": "وضعیت صعودی ابر و خطوط ایچیموکو",
    "trend_state_consensus": "تأیید جهت روند با سوپرترند و SAR",
    "macd_hist_positive": "هیستوگرام MACD مثبت",
    "rsi_healthy": "RSI در محدوده سالم ۵۰ تا ۶۸",
    "roc_positive": "شتاب بازده ۱۲ جلسه‌ای مثبت",
    "volume_expansion": "حجم بیشتر از میانگین ۲۰ روزه",
    "cmf_positive": "جریان نقدینگی چایکین مثبت",
    "adx_trend_confirmed": "قدرت روند با ADX و DI تأیید شده",
}

MAX_SCORE = 100


def _number(value):
    """Return a finite float or None for missing/invalid indicator values."""
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _component_values(row):
    """Return independent evidence components; each value is in [0, 1]."""
    v = {key: _number(row.get(key)) for key in (
        "close", "SMA_20", "SMA_50", "EMA_12", "EMA_26", "MACD_HIST",
        "RSI_14", "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW",
        "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN", "SUPERTREND_DIRECTION",
        "SAR_DIRECTION", "ADX_14", "PLUS_DI_14", "MINUS_DI_14",
        "volume", "VOLUME_SMA_20", "CMF_20", "ROC_12",
    )}
    out = {}

    def add(name, required, predicate):
        vals = [v[k] for k in required]
        if any(x is None for x in vals):
            out[name] = None
        else:
            out[name] = 1.0 if predicate(vals) else 0.0

    add("close_above_sma20", ("close", "SMA_20"), lambda x: x[0] > x[1])
    add("sma20_above_sma50", ("SMA_20", "SMA_50"), lambda x: x[0] > x[1])
    add("ema12_above_ema26", ("EMA_12", "EMA_26"), lambda x: x[0] > x[1])
    add(
        "ichimoku_bullish",
        ("close", "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW",
         "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN"),
        lambda x: x[0] > max(x[1], x[2]) and x[3] > x[4] and x[0] > x[4],
    )
    # Supertrend and SAR are two highly correlated trend-following measures;
    # their average is one component, not two independent votes.
    st, sar = v["SUPERTREND_DIRECTION"], v["SAR_DIRECTION"]
    out["trend_state_consensus"] = (
        (float(st == 1) + float(sar == 1)) / 2
        if st is not None and sar is not None else
        (float(st == 1) if st is not None else
         float(sar == 1) if sar is not None else None)
    )
    add("macd_hist_positive", ("MACD_HIST",), lambda x: x[0] > 0)
    add("rsi_healthy", ("RSI_14",), lambda x: 50 <= x[0] <= 68)
    add("roc_positive", ("ROC_12",), lambda x: x[0] > 0)
    add(
        "volume_expansion", ("volume", "VOLUME_SMA_20"),
        lambda x: x[1] > 0 and x[0] >= 1.2 * x[1],
    )
    add("cmf_positive", ("CMF_20",), lambda x: x[0] > 0)
    add(
        "adx_trend_confirmed", ("ADX_14", "PLUS_DI_14", "MINUS_DI_14"),
        lambda x: x[0] >= 20 and x[1] > x[2],
    )
    return out


FAMILY_COMPONENTS = {
    "trend": (
        "close_above_sma20", "sma20_above_sma50", "ema12_above_ema26",
        "ichimoku_bullish", "trend_state_consensus",
    ),
    "momentum": ("macd_hist_positive", "rsi_healthy", "roc_positive"),
    "participation": ("volume_expansion", "cmf_positive"),
    "trend_strength": ("adx_trend_confirmed",),
}


def score_latest_signal(indicators: pd.DataFrame, excluded_rules=None) -> dict:
    """Score the latest row with fixed family weights and explicit coverage."""
    if indicators is None or indicators.empty:
        return {
            "ready": False, "score": None, "points": 0,
            "available_points": 0, "max_points": MAX_SCORE,
            "rating": "insufficient_data", "reasons": [],
            "unavailable": list(COMPONENT_DESCRIPTIONS),
            "family_scores": {}, "components": {},
        }

    values = _component_values(indicators.iloc[-1])
    excluded = set(excluded_rules or ())
    for name in excluded:
        if name in values:
            values[name] = None

    points = 0.0
    available_points = 0.0
    reasons, unavailable = [], []
    family_scores = {}

    for family, component_names in FAMILY_COMPONENTS.items():
        usable = [values[name] for name in component_names if values[name] is not None]
        missing = [name for name in component_names if values[name] is None]
        unavailable.extend(missing)
        if not usable:
            family_scores[family] = {
                "weight": FAMILY_WEIGHTS[family], "available": False,
                "score": None, "components_available": 0,
            }
            continue

        family_fraction = sum(usable) / len(usable)
        earned = FAMILY_WEIGHTS[family] * family_fraction
        points += earned
        available_points += FAMILY_WEIGHTS[family]
        family_scores[family] = {
            "weight": FAMILY_WEIGHTS[family],
            "available": True,
            "score": round(family_fraction * 100, 2),
            "earned_points": round(earned, 2),
            "components_available": len(usable),
            "components_total": len(component_names),
        }
        for name in component_names:
            value = values[name]
            if value is not None and value > 0:
                reasons.append(COMPONENT_DESCRIPTIONS[name])

    ready = available_points >= 60
    normalized = round(points / available_points * 100, 2) if ready else None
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
        "points": round(points, 2),
        "available_points": round(available_points, 2),
        "max_points": MAX_SCORE,
        "rating": rating,
        "reasons": reasons,
        "unavailable": unavailable,
        "family_scores": family_scores,
        "components": values,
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
