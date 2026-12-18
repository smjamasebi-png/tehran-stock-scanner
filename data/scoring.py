"""Graded, correlation-aware technical scoring for Tehran market symbols.

Indicator evidence is continuous rather than binary so that a marginally
positive reading does not receive the same score as a strong, well-separated
trend. Correlated indicators remain capped inside evidence families.
"""
from __future__ import annotations

import math
import pandas as pd


FAMILY_WEIGHTS = {
    "trend": 40,
    "momentum": 25,
    "participation": 15,
    "trend_strength": 20,
}

COMPONENT_DESCRIPTIONS = {
    "close_above_sma20": "قیمت نسبت به میانگین ۲۰ روزه",
    "sma20_above_sma50": "روند میانگین ۲۰ نسبت به ۵۰ روزه",
    "ema12_above_ema26": "روند کوتاه‌مدت EMA",
    "ichimoku_bullish": "موقعیت قیمت و خطوط ایچیموکو",
    "trend_state_consensus": "هم‌جهتی سوپرترند و SAR",
    "macd_hist_positive": "شتاب MACD",
    "rsi_healthy": "تعادل RSI",
    "roc_positive": "شتاب بازده ۱۲ جلسه‌ای",
    "volume_expansion": "گسترش حجم معاملات",
    "cmf_positive": "جریان نقدینگی چایکین",
    "adx_trend_confirmed": "قدرت و جهت روند ADX/DI",
    "anchored_vwap_support": "قیمت نسبت به VWAP لنگرشده",
    "pullback_quality": "کیفیت پولبک در بستر روند",
    "mfi_healthy": "تعادل شاخص جریان نقدینگی",
    "oscillator_consensus": "هم‌جهتی استوکاستیک، CCI و ویلیامز",
    "squeeze_context": "فشردگی نوسان بولینگر/کلتنر",
    "relative_volume": "حجم نسبی معاملات",
    "obv_accumulation": "تأیید حجم با OBV",
    "ad_accumulation": "انباشت/توزیع قیمت و حجم",
}

MAX_SCORE = 100
MINIMUM_SCORE_COVERAGE = 70.0
CORE_SCORE_FAMILY_MINIMUM_COVERAGE = 0.40
CORE_SCORE_FAMILIES = ("trend", "momentum", "participation")


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _signed_grade(value, scale):
    """Map a signed normalized spread to [0,1], with 0.5 at neutral."""
    if value is None:
        return None
    return max(0.0, min(1.0, 0.5 + 0.5 * math.tanh(value / scale)))


def _ratio_grade(numerator, denominator, scale):
    if numerator is None or denominator is None or denominator == 0:
        return None
    return _signed_grade(numerator / denominator - 1.0, scale)


def _component_values(row):
    v = {key: _number(row.get(key)) for key in (
        "close", "SMA_20", "SMA_50", "EMA_12", "EMA_26", "MACD_HIST",
        "RSI_14", "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW",
        "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN", "SUPERTREND_DIRECTION",
        "SAR_DIRECTION", "ADX_14", "PLUS_DI_14", "MINUS_DI_14",
        "volume", "VOLUME_SMA_20", "CMF_20", "ROC_12",
        "ANCHORED_VWAP_60L", "OBV", "OBV_EMA_20", "AD_LINE",
        "AD_LINE_EMA_20", "RELATIVE_VOLUME_20", "MFI_14",
        "BB_WIDTH_PERCENTILE_120", "PULLBACK_QUALITY", "STOCH_K", "STOCH_D",
        "CCI_20", "WILLIAMS_R",
    )}
    out = {}
    out["close_above_sma20"] = _ratio_grade(v["close"], v["SMA_20"], 0.03)
    out["sma20_above_sma50"] = _ratio_grade(v["SMA_20"], v["SMA_50"], 0.05)
    out["ema12_above_ema26"] = _ratio_grade(v["EMA_12"], v["EMA_26"], 0.03)

    cloud_keys = (
        "close", "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW",
        "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN",
    )
    if all(v[k] is not None for k in cloud_keys):
        cloud_values = (
            _ratio_grade(v["close"], max(v["ICHIMOKU_CLOUD_A_NOW"], v["ICHIMOKU_CLOUD_B_NOW"]), 0.04),
            _ratio_grade(v["ICHIMOKU_TENKAN"], v["ICHIMOKU_KIJUN"], 0.03),
            _ratio_grade(v["close"], v["ICHIMOKU_KIJUN"], 0.04),
        )
        out["ichimoku_bullish"] = sum(cloud_values) / len(cloud_values)
    else:
        out["ichimoku_bullish"] = None

    st, sar = v["SUPERTREND_DIRECTION"], v["SAR_DIRECTION"]
    out["anchored_vwap_support"] = _ratio_grade(v["close"], v["ANCHORED_VWAP_60L"], 0.035)

    out["trend_state_consensus"] = (
        (float(st > 0) + float(sar > 0)) / 2
        if st is not None and sar is not None else
        (float(st > 0) if st is not None else
         float(sar > 0) if sar is not None else None)
    )

    out["macd_hist_positive"] = (
        _signed_grade(v["MACD_HIST"] / v["close"], 0.015)
        if v["MACD_HIST"] is not None and v["close"] not in (None, 0) else None
    )
    out["rsi_healthy"] = (
        max(0.0, min(1.0, 1.0 - abs(v["RSI_14"] - 60.0) / 45.0))
        if v["RSI_14"] is not None else None
    )
    out["mfi_healthy"] = (
        max(0.0, min(1.0, 1.0 - abs(v["MFI_14"] - 55.0) / 50.0))
        if v["MFI_14"] is not None else None
    )
    oscillator_readings = []
    if v["STOCH_K"] is not None and v["STOCH_D"] is not None:
        oscillator_readings.append(_signed_grade((v["STOCH_K"] + v["STOCH_D"] - 100.0) / 100.0, 0.45))
    if v["CCI_20"] is not None:
        oscillator_readings.append(_signed_grade(v["CCI_20"] / 200.0, 0.50))
    if v["WILLIAMS_R"] is not None:
        oscillator_readings.append(_signed_grade((v["WILLIAMS_R"] + 50.0) / 50.0, 0.60))
    out["oscillator_consensus"] = (
        sum(oscillator_readings) / len(oscillator_readings)
        if oscillator_readings else None
    )
    out["squeeze_context"] = (
        max(0.0, min(1.0, 1.0 - v["BB_WIDTH_PERCENTILE_120"]))
        if v["BB_WIDTH_PERCENTILE_120"] is not None else None
    )
    out["roc_positive"] = (
        _signed_grade(v["ROC_12"] / 100.0, 0.10)
        if v["ROC_12"] is not None else None
    )
    out["volume_expansion"] = (
        max(0.0, min(1.0, (v["volume"] / v["VOLUME_SMA_20"]) / 2.5))
        if v["volume"] is not None and v["VOLUME_SMA_20"] not in (None, 0) else None
    )
    out["obv_accumulation"] = (
        _signed_grade((v["OBV"] - v["OBV_EMA_20"]) / max(abs(v["OBV_EMA_20"]), 1.0), 0.05)
        if v["OBV"] is not None and v["OBV_EMA_20"] is not None else None
    )
    out["ad_accumulation"] = (
        _signed_grade((v["AD_LINE"] - v["AD_LINE_EMA_20"]) / max(abs(v["AD_LINE_EMA_20"]), 1.0), 0.05)
        if v["AD_LINE"] is not None and v["AD_LINE_EMA_20"] is not None else None
    )
    out["relative_volume"] = (
        max(0.0, min(1.0, v["RELATIVE_VOLUME_20"] / 2.0))
        if v["RELATIVE_VOLUME_20"] is not None else None
    )
    out["pullback_quality"] = (
        max(0.0, min(1.0, v["PULLBACK_QUALITY"]))
        if v["PULLBACK_QUALITY"] is not None else None
    )
    out["cmf_positive"] = (
        max(0.0, min(1.0, 0.5 + v["CMF_20"] / 0.4))
        if v["CMF_20"] is not None else None
    )

    adx, plus, minus = v["ADX_14"], v["PLUS_DI_14"], v["MINUS_DI_14"]
    if (adx is not None and plus is not None and minus is not None
            and 0.0 <= adx <= 100.0 and plus >= 0.0 and minus >= 0.0
            and plus + minus > 0.0):
        # ADX measures strength, not direction. Keep a neutral 0.5 baseline,
        # then let DI imbalance move the grade symmetrically around neutral.
        strength = max(0.0, min(1.0, adx / 40.0))
        directional_bias = (plus - minus) / (plus + minus)
        out["adx_trend_confirmed"] = 0.5 + 0.5 * strength * directional_bias
    else:
        out["adx_trend_confirmed"] = None
    return out


FAMILY_COMPONENTS = {
    "trend": (
        "close_above_sma20", "sma20_above_sma50", "ema12_above_ema26",
        "ichimoku_bullish", "trend_state_consensus", "anchored_vwap_support", "pullback_quality",
    ),
    "momentum": ("macd_hist_positive", "rsi_healthy", "roc_positive", "mfi_healthy", "oscillator_consensus"),
    "participation": ("volume_expansion", "relative_volume", "cmf_positive", "obv_accumulation", "ad_accumulation"),
    "trend_strength": ("adx_trend_confirmed",),
}


def score_latest_signal(indicators: pd.DataFrame, excluded_rules=None) -> dict:
    if indicators is None or indicators.empty:
        return {
            "ready": False, "score": None, "points": 0,
            "available_points": 0, "max_points": MAX_SCORE,
            "rating": "insufficient_data", "reasons": [],
            "unavailable": list(COMPONENT_DESCRIPTIONS),
            "family_scores": {}, "components": {},
            "signal_quality_score": None,
            "signal_quality_label": "insufficient_data",
            "signal_quality_calibration": "uncalibrated_not_probability",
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
        fraction = sum(usable) / len(usable)
        component_coverage = len(usable) / len(component_names)
        available_weight = FAMILY_WEIGHTS[family] * component_coverage
        earned = available_weight * fraction
        points += earned
        available_points += available_weight
        family_scores[family] = {
            "weight": FAMILY_WEIGHTS[family],
            "available_weight": round(available_weight, 2),
            "coverage_fraction": round(component_coverage, 4),
            "available": True,
            "score": round(fraction * 100, 2),
            "earned_points": round(earned, 2),
            "components_available": len(usable),
            "components_total": len(component_names),
        }
        for name in component_names:
            value = values[name]
            if value is not None and value >= 0.60:
                reasons.append(COMPONENT_DESCRIPTIONS[name])

    core_coverage_passed = all(
        (family_scores.get(family) or {}).get("coverage_fraction", 0.0)
        >= CORE_SCORE_FAMILY_MINIMUM_COVERAGE
        for family in CORE_SCORE_FAMILIES
    )
    coverage_passed = available_points >= MINIMUM_SCORE_COVERAGE
    ready = coverage_passed and core_coverage_passed
    normalized = round(points / available_points * 100, 2) if ready else None
    if not ready:
        rating = "insufficient_data"
    elif normalized >= 75:
        rating = "strong"
    elif normalized >= 60:
        rating = "watch"
    else:
        rating = "weak"

    latest = indicators.iloc[-1]
    failed_breakout = latest.get("FAILED_UPSIDE_BREAKOUT")
    confirmed_breakout = latest.get("CONFIRMED_UPSIDE_BREAKOUT")
    quality_score = None
    quality_label = "insufficient_data"
    if ready and normalized is not None:
        coverage = available_points / MAX_SCORE
        available_family_scores = [v["score"] for v in family_scores.values() if v.get("available")]
        family_confluence = (sum(score >= 60 for score in available_family_scores) / len(available_family_scores)) if available_family_scores else 0.0
        # A separate heuristic combines signal strength, data coverage and
        # cross-family agreement. It is explicitly NOT a success probability.
        quality_score = 0.60 * normalized + 25.0 * coverage + 15.0 * family_confluence
        if failed_breakout is not None and not pd.isna(failed_breakout) and bool(failed_breakout):
            quality_score -= 12.0
        quality_score = round(max(0.0, min(100.0, quality_score)), 2)
        quality_label = "high_heuristic" if quality_score >= 80 else ("moderate_heuristic" if quality_score >= 65 else "low_heuristic")
    breakout_status = "failed_upside_breakout" if failed_breakout is not None and not pd.isna(failed_breakout) and bool(failed_breakout) else ("confirmed_upside_breakout" if confirmed_breakout is not None and not pd.isna(confirmed_breakout) and bool(confirmed_breakout) else "no_confirmed_breakout")
    return {
        "ready": ready, "score": normalized,
        "signal_quality_score": quality_score,
        "signal_quality_label": quality_label,
        "signal_quality_calibration": "uncalibrated_not_probability",
        "signal_quality_method": "technical_strength_60pct_data_coverage_25pct_family_confluence_15pct_failed_breakout_penalty_12",
        "breakout_status": breakout_status,
        "points": round(points, 2),
        "available_points": round(available_points, 2),
        "score_coverage_pct": round(available_points / MAX_SCORE * 100, 2),
        "minimum_score_coverage_pct": MINIMUM_SCORE_COVERAGE,
        "core_family_coverage_threshold": CORE_SCORE_FAMILY_MINIMUM_COVERAGE,
        "core_family_coverage_passed": core_coverage_passed,
        "max_points": MAX_SCORE, "rating": rating,
        "reasons": reasons, "unavailable": unavailable,
        "family_scores": family_scores, "components": values,
    }


def add_volume_average(indicators: pd.DataFrame) -> pd.DataFrame:
    if indicators is None:
        return pd.DataFrame()
    result = indicators.copy()
    if "volume" not in result.columns:
        raise ValueError("Missing required column: volume")
    result["VOLUME_SMA_20"] = pd.to_numeric(
        result["volume"], errors="coerce"
    ).rolling(20, min_periods=20).mean()
    return result
