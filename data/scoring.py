"""De-correlated, graded technical scoring for Tehran Stock Exchange symbols.

Correlated indicators are grouped into evidence families so one trend regime
cannot earn repeated full credit from several near-duplicate indicators.
All component scores are bounded 0..100; missing inputs are excluded from the
available-weight denominator and reported explicitly.
"""
from __future__ import annotations

import math
import pandas as pd


# Family weights total 100. No Elliott/classical pattern or divergence weight
# is applied until incremental predictive value is demonstrated out-of-sample.
FAMILY_WEIGHTS = {
    "trend": 30.0,
    "momentum": 20.0,
    "ichimoku": 15.0,
    "trend_quality": 20.0,
    "volume_confirmation": 15.0,
}
MAX_SCORE = sum(FAMILY_WEIGHTS.values())


def _number(value):
    """Return a finite float or None for missing/invalid indicator values."""
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _graded_ratio(left, right, scale):
    """Map a relative spread to 0..100; zero spread is neutral (50)."""
    if left is None or right is None or right == 0:
        return None
    spread = left / right - 1.0
    return 50.0 + 50.0 * math.tanh(spread / scale)


def _graded_signed(value, scale):
    """Map a signed normalized indicator to 0..100."""
    if value is None:
        return None
    return 50.0 + 50.0 * math.tanh(value / scale)


def _rsi_score(value):
    """Reward constructive momentum, while reducing scores for extremes."""
    if value is None:
        return None
    # 58 is the preferred center; 35 and 82 map close to the lower tail.
    distance = abs(value - 58.0)
    return max(0.0, min(100.0, 100.0 - distance * (100.0 / 47.0)))


def _adx_direction_score(adx, plus_di, minus_di):
    if any(v is None for v in (adx, plus_di, minus_di)):
        return None
    if plus_di + minus_di <= 0:
        return None
    directional_balance = (plus_di - minus_di) / (plus_di + minus_di)
    strength = max(0.0, min(1.0, adx / 40.0))
    return max(0.0, min(100.0, 50.0 + 50.0 * strength * directional_balance))


def _mean_available(values):
    valid = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    return sum(valid) / len(valid) if valid else None


def score_latest_signal(indicators: pd.DataFrame, excluded_rules=None) -> dict:
    """Score the latest row with five de-correlated evidence families.

    Family scores are graded rather than a stack of binary pass/fail bonuses.
    Missing indicators reduce available coverage, not the score as bearish.
    """
    if indicators is None or indicators.empty:
        return {
            "ready": False, "score": None, "points": 0.0,
            "available_points": 0.0, "max_points": MAX_SCORE,
            "rating": "insufficient_data", "reasons": [],
            "unavailable": list(FAMILY_WEIGHTS),
            "family_scores": {},
        }

    row = indicators.iloc[-1]
    v = {key: _number(row.get(key)) for key in (
        "close", "SMA_20", "SMA_50", "EMA_12", "EMA_26",
        "MACD_HIST", "RSI_14", "ROC_12",
        "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW",
        "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN",
        "SUPERTREND_DIRECTION", "SAR_DIRECTION",
        "ADX_14", "PLUS_DI_14", "MINUS_DI_14",
        "volume", "VOLUME_SMA_20", "MFI_14", "CMF_20",
        "OBV", "OBV_EMA_20",
    )}
    excluded = set(excluded_rules or ())
    family_components = {
        "trend": [
            ("price_vs_sma20", _graded_ratio(v["close"], v["SMA_20"], 0.04)),
            ("sma20_vs_sma50", _graded_ratio(v["SMA_20"], v["SMA_50"], 0.04)),
            ("ema12_vs_ema26", _graded_ratio(v["EMA_12"], v["EMA_26"], 0.03)),
        ],
        "momentum": [
            ("macd_histogram", _graded_signed(
                v["MACD_HIST"] / v["close"] if v["MACD_HIST"] is not None and v["close"] not in (None, 0) else None,
                0.008,
            )),
            ("roc12", _graded_signed(v["ROC_12"], 8.0)),
            ("rsi_balance", _rsi_score(v["RSI_14"])),
        ],
        "ichimoku": [
            ("price_vs_cloud", _graded_ratio(
                v["close"],
                max(v["ICHIMOKU_CLOUD_A_NOW"], v["ICHIMOKU_CLOUD_B_NOW"])
                if v["ICHIMOKU_CLOUD_A_NOW"] is not None and v["ICHIMOKU_CLOUD_B_NOW"] is not None else None,
                0.05,
            )),
            ("tenkan_vs_kijun", _graded_ratio(v["ICHIMOKU_TENKAN"], v["ICHIMOKU_KIJUN"], 0.04)),
            ("price_vs_kijun", _graded_ratio(v["close"], v["ICHIMOKU_KIJUN"], 0.04)),
        ],
        "trend_quality": [
            ("supertrend_direction", (
                100.0 if v["SUPERTREND_DIRECTION"] == 1 else
                0.0 if v["SUPERTREND_DIRECTION"] == -1 else None
            )),
            ("sar_direction", (
                100.0 if v["SAR_DIRECTION"] == 1 else
                0.0 if v["SAR_DIRECTION"] == -1 else None
            )),
            ("adx_directional_strength", _adx_direction_score(
                v["ADX_14"], v["PLUS_DI_14"], v["MINUS_DI_14"]
            )),
        ],
        "volume_confirmation": [
            ("volume_expansion", (
                _graded_ratio(v["volume"], v["VOLUME_SMA_20"], 0.50)
                if "volume_expansion" not in excluded else None
            )),
            ("money_flow_index", _graded_signed(
                v["MFI_14"] - 50.0 if v["MFI_14"] is not None else None, 20.0
            )),
            ("chaikin_money_flow", _graded_signed(v["CMF_20"], 0.15)),
            ("obv_trend", (
                100.0 if v["OBV"] is not None and v["OBV_EMA_20"] is not None and v["OBV"] > v["OBV_EMA_20"] else
                0.0 if v["OBV"] is not None and v["OBV_EMA_20"] is not None and v["OBV"] < v["OBV_EMA_20"] else
                50.0 if v["OBV"] is not None and v["OBV_EMA_20"] is not None else None
            )),
        ],
    }

    family_scores = {}
    unavailable = []
    reasons = []
    points = 0.0
    available = 0.0
    for family, weight in FAMILY_WEIGHTS.items():
        components = family_components[family]
        values = [value for _, value in components if value is not None]
        if not values:
            unavailable.append(family)
            family_scores[family] = None
            continue
        family_score = _mean_available(values)
        family_scores[family] = round(family_score, 2)
        points += weight * family_score / 100.0
        available += weight
        if family_score >= 60.0:
            reasons.append(f"{family}:{family_score:.1f}")

    # Require at least 75% of the total evidence weight, and at least three
    # distinct families. A score with thin coverage is not rankable.
    ready = available >= 75.0 and sum(x is not None for x in family_scores.values()) >= 3
    normalized = round(points / available * 100.0, 2) if ready and available else None
    if not ready:
        rating = "insufficient_data"
    elif normalized >= 75.0:
        rating = "strong"
    elif normalized >= 60.0:
        rating = "watch"
    else:
        rating = "weak"

    return {
        "ready": ready,
        "score": normalized,
        "points": round(points, 2),
        "available_points": round(available, 2),
        "max_points": MAX_SCORE,
        "rating": rating,
        "reasons": reasons,
        "unavailable": unavailable,
        "family_scores": family_scores,
        "scoring_method": "graded_decorrelated_families_v2",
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
