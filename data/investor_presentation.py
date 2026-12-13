"""Investor-facing technical report and multi-horizon chart pack.

Scores and wave labels are transparent diagnostics, not calibrated probabilities.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from data.chart_reports import validate_png_file


# Chart-history/lookback windows only; these labels are not holding horizons.
TECHNICAL_LOOKBACK_SPECS = [
    ("1w", "D", 5, 5), ("1m", "D", 20, 20), ("3m", "D", 60, 60),
    ("6m", "D", 120, 120), ("1y", "D", 240, 240),
    ("3y", "W-FRI", 120, 156), ("5y", "W-FRI", 200, 260),
    ("10y", "ME", 100, 120), ("15y", "ME", 150, 180),
    ("20y", "ME", 200, 240),
]
# Actual trading horizons: 1-2 weeks ~= 10 sessions; 3-6 months ~= 120 sessions.
TRADE_HORIZON_SPECS = [
    ("short_term_1_2w", "کوتاه‌مدت (۱ تا ۲ هفته)", 10),
    ("medium_term_3_6m", "میان‌مدت (۳ تا ۶ ماه)", 120),
]




INDICATOR_FIELDS = [
    "RSI_14", "MACD", "MACD_SIGNAL", "MACD_HIST", "BB_MIDDLE", "BB_UPPER", "BB_LOWER",
    "ATR_14", "PLUS_DI_14", "MINUS_DI_14", "ADX_14",
    "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN", "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW",
    "ICHIMOKU_SENKOU_A", "ICHIMOKU_SENKOU_B", "ICHIMOKU_CHIKOU_LAG",
    "STOCH_K", "STOCH_D", "CCI_20", "OBV", "OBV_EMA_20", "MFI_14", "CMF_20",
    "ANCHORED_VWAP_60L", "AD_LINE", "AD_LINE_EMA_20", "RELATIVE_VOLUME_20",
    "BB_WIDTH", "KELTNER_UPPER", "KELTNER_LOWER", "BB_KC_SQUEEZE",
    "PULLBACK_QUALITY", "BB_WIDTH_PERCENTILE_120", "SUPERTREND",
    "SUPERTREND_DIRECTION", "SAR", "SAR_DIRECTION", "WILLIAMS_R", "ROC_12",
    "FIB_HIGH_120", "FIB_LOW_120", "FIB_236", "FIB_382", "FIB_500", "FIB_618", "FIB_786",
    "DONCHIAN_UPPER_20", "DONCHIAN_LOWER_20", "DONCHIAN_MIDDLE_20",
    "FAILED_UPSIDE_BREAKOUT", "CONFIRMED_UPSIDE_BREAKOUT",
]

INDICATOR_LABELS = {
    "RSI_14": "RSI 14", "MACD": "MACD", "MACD_SIGNAL": "MACD Signal",
    "MACD_HIST": "MACD Histogram", "BB_MIDDLE": "Bollinger Mid",
    "BB_UPPER": "Bollinger Upper", "BB_LOWER": "Bollinger Lower",
    "ATR_14": "ATR 14", "PLUS_DI_14": "+DI 14", "MINUS_DI_14": "-DI 14",
    "ADX_14": "ADX 14", "ICHIMOKU_TENKAN": "Ichimoku Tenkan",
    "ICHIMOKU_KIJUN": "Ichimoku Kijun", "ICHIMOKU_CLOUD_A_NOW": "Ichimoku Cloud A (current)",
    "ICHIMOKU_CLOUD_B_NOW": "Ichimoku Cloud B (current)", "ICHIMOKU_SENKOU_A": "Ichimoku Senkou A (plot)",
    "ICHIMOKU_SENKOU_B": "Ichimoku Senkou B (plot)", "ICHIMOKU_CHIKOU_LAG": "Ichimoku Chikou",
    "STOCH_K": "Stochastic %K", "STOCH_D": "Stochastic %D", "CCI_20": "CCI 20",
    "OBV": "OBV", "OBV_EMA_20": "OBV EMA 20", "MFI_14": "MFI 14",
    "CMF_20": "Chaikin Money Flow", "ANCHORED_VWAP_60L": "Anchored VWAP (60L)",
    "AD_LINE": "Accumulation/Distribution", "AD_LINE_EMA_20": "A/D EMA 20",
    "RELATIVE_VOLUME_20": "Relative Volume 20", "BB_WIDTH": "Bollinger Width",
    "KELTNER_UPPER": "Keltner Upper", "KELTNER_LOWER": "Keltner Lower",
    "BB_KC_SQUEEZE": "Bollinger/Keltner Squeeze", "PULLBACK_QUALITY": "Pullback Quality",
    "BB_WIDTH_PERCENTILE_120": "Bollinger Width Percentile 120",
    "SUPERTREND": "Supertrend", "SUPERTREND_DIRECTION": "Supertrend Direction",
    "SAR": "Parabolic SAR", "SAR_DIRECTION": "SAR Direction", "WILLIAMS_R": "Williams %R",
    "ROC_12": "ROC 12", "FIB_HIGH_120": "Fibonacci High 120", "FIB_LOW_120": "Fibonacci Low 120",
    "FIB_236": "Fibonacci 23.6%", "FIB_382": "Fibonacci 38.2%", "FIB_500": "Fibonacci 50%",
    "FIB_618": "Fibonacci 61.8%", "FIB_786": "Fibonacci 78.6%",
    "DONCHIAN_UPPER_20": "Donchian Upper 20", "DONCHIAN_LOWER_20": "Donchian Lower 20",
    "DONCHIAN_MIDDLE_20": "Donchian Mid 20", "FAILED_UPSIDE_BREAKOUT": "Failed Upside Breakout",
    "CONFIRMED_UPSIDE_BREAKOUT": "Confirmed Upside Breakout",
}



def _positive_number(value) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) and number > 0 else None
    except (TypeError, ValueError):
        return None


def _trade_plan_execution_status(plan: dict | None) -> str:
    """Only call a setup defined when entry, invalidation and first target are coherent."""
    if not isinstance(plan, dict) or not plan:
        return "no_valid_trade_plan"
    pullback = str(plan.get("pullback_entry_status", "")).lower()
    breakout = str(plan.get("breakout_status", "")).lower()

    entry_low = _positive_number(plan.get("pullback_entry_low"))
    entry_high = _positive_number(plan.get("pullback_entry_high"))
    pullback_stop = _positive_number(plan.get("pullback_stop_loss"))
    pullback_target = _positive_number(plan.get("pullback_target_1"))
    pullback_valid = bool(
        pullback == "available" and entry_low and entry_high and pullback_stop
        and pullback_target and entry_low <= entry_high
        and pullback_stop < entry_low and pullback_target > entry_high
    )
    if pullback_valid:
        return "conditional_pullback_zone_defined"

    retest_low = _positive_number(plan.get("breakout_retest_zone_low"))
    retest_high = _positive_number(plan.get("breakout_retest_zone_high"))
    breakout_stop = _positive_number(plan.get("breakout_stop_loss"))
    breakout_target = _positive_number(plan.get("breakout_target_1"))
    trigger = _positive_number(plan.get("breakout_trigger"))
    breakout_valid = bool(
        retest_low and retest_high and breakout_stop and breakout_target
        and retest_low <= retest_high and breakout_stop < retest_low
        and breakout_target > retest_high
    )
    if breakout == "retest_confirmed" and breakout_valid:
        return "breakout_retest_confirmed"
    if breakout == "close_above_resistance_needs_retest" and breakout_valid:
        return "wait_for_breakout_retest"
    if breakout == "confirmed_close_required" and breakout_valid and trigger:
        return "wait_for_confirmed_breakout_close"
    return "no_actionable_entry"


def _indicator_snapshot(frame: pd.DataFrame) -> dict:
    if frame is None or frame.empty:
        return {}
    row = frame.iloc[-1]
    result = {}
    for field in INDICATOR_FIELDS:
        value = row.get(field)
        if value is None or pd.isna(value):
            result[field] = None
        elif field in {"BB_KC_SQUEEZE", "FAILED_UPSIDE_BREAKOUT", "CONFIRMED_UPSIDE_BREAKOUT"}:
            result[field] = bool(value)
        elif field.endswith("_DIRECTION"):
            result[field] = int(value)
        else:
            result[field] = float(value)
    return result


def _indicator_interpretation(snapshot: dict, close: float) -> str:
    def val(key):
        value = snapshot.get(key)
        return float(value) if value is not None else None
    parts = []
    rsi = val("RSI_14")
    if rsi is not None:
        parts.append(f"RSI {rsi:.1f} ({'اشباع خرید' if rsi >= 70 else 'اشباع فروش' if rsi <= 30 else 'میانه'})")
    adx = val("ADX_14")
    pdi, mdi = val("PLUS_DI_14"), val("MINUS_DI_14")
    if adx is not None:
        parts.append(f"ADX {adx:.1f} ({'روند قوی‌تر' if adx >= 25 else 'روند کم‌قدرت'})")
    if pdi is not None and mdi is not None:
        parts.append(f"جهت DMI {'صعودی' if pdi > mdi else 'نزولی' if mdi > pdi else 'خنثی'}")
    st = val("SUPERTREND_DIRECTION")
    sar = val("SAR_DIRECTION")
    if st is not None:
        parts.append(f"سوپرترند {'صعودی' if st > 0 else 'نزولی' if st < 0 else 'نامشخص'}")
    if sar is not None:
        parts.append(f"SAR {'صعودی' if sar > 0 else 'نزولی' if sar < 0 else 'نامشخص'}")
    macd, signal = val("MACD"), val("MACD_SIGNAL")
    if macd is not None and signal is not None:
        parts.append(f"MACD {'بالای' if macd > signal else 'پایین' if macd < signal else 'برابر'} خط سیگنال")
    mfi, cmf = val("MFI_14"), val("CMF_20")
    if mfi is not None:
        parts.append(f"MFI {mfi:.1f}")
    if cmf is not None:
        parts.append(f"CMF {cmf:+.3f} ({'ورود پول' if cmf > 0 else 'خروج پول' if cmf < 0 else 'خنثی'})")
    rv = val("RELATIVE_VOLUME_20")
    if rv is not None:
        parts.append(f"حجم نسبی {rv:.2f}x")
    avwap = val("ANCHORED_VWAP_60L")
    if avwap is not None:
        parts.append(f"قیمت {'بالای' if close > avwap else 'پایین' if close < avwap else 'روی'} VWAP لنگرشده")
    if snapshot.get("BB_KC_SQUEEZE") is not None:
        parts.append("فشردگی بولینگر/کلتنر فعال" if snapshot["BB_KC_SQUEEZE"] else "فشردگی بولینگر/کلتنر فعال نیست")
    if snapshot.get("FAILED_UPSIDE_BREAKOUT"):
        parts.append("هشدار شکست ناموفق صعودی")
    if snapshot.get("CONFIRMED_UPSIDE_BREAKOUT"):
        parts.append("شکست صعودی تأییدشده")
    pullback = val("PULLBACK_QUALITY")
    if pullback is not None:
        parts.append(f"کیفیت پولبک {pullback:.2f}/1")
    return "؛ ".join(parts) or "مقادیر اندیکاتورها برای تفسیر در دسترس نیست"


def _obj(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            result = json.loads(value)
            return result if isinstance(result, dict) else {}
        except Exception:
            return {}
    return {}


def _fmt(value, digits=1):
    try:
        x = float(value)
        return f"{x:,.{digits}f}" if math.isfinite(x) else "ناموجود"
    except (TypeError, ValueError):
        return "ناموجود"


def _horizon_score(frame: pd.DataFrame) -> dict:
    """Continuous, bounded trend/momentum diagnostic; never a success probability."""
    close = pd.to_numeric(frame.get("close"), errors="coerce").dropna()
    close = close[close > 0]
    count = len(close)
    if count < 5:
        return {"status": "insufficient_history", "score": None, "bars": int(count)}

    last = float(close.iloc[-1])
    # Each component contributes a graded value rather than a binary pass/fail.
    # This avoids routine 100-point saturation when all available averages align.
    sma_specs = (
        (5, 15, 0.020), (10, 15, 0.035), (20, 25, 0.060),
        (50, 20, 0.100), (100, 15, 0.160), (200, 10, 0.240),
    )
    components = []
    checks = []
    for period, weight, scale in sma_specs:
        if count < period:
            continue
        average = float(close.rolling(period, min_periods=period).mean().iloc[-1])
        if not np.isfinite(average) or average <= 0:
            continue
        spread = last / average - 1.0
        component_score = 50.0 + 40.0 * float(np.tanh(spread / (scale * 2.5)))
        components.append((weight, component_score))
        checks.append({
            "rule": f"close_vs_sma{period}",
            "pass": bool(last > average),
            "spread_pct": round(spread * 100, 3),
            "component_score": round(component_score, 2),
            "weight": weight,
        })

    # Momentum uses a shorter fraction of the available window for very short
    # horizons, and a 14-bar lookback for longer windows.
    momentum_bars = min(14, max(2, count - 1))
    prior = float(close.iloc[-1 - momentum_bars])
    momentum_return = last / prior - 1.0 if prior > 0 else 0.0
    momentum_scale = 0.025 if count <= 5 else 0.06 if count <= 20 else 0.12
    momentum_score = 50.0 + 40.0 * float(np.tanh(momentum_return / (momentum_scale * 2.5)))
    components.append((10 if count > 5 else 25, momentum_score))
    checks.append({
        "rule": f"positive_{momentum_bars}_bar_momentum",
        "pass": bool(momentum_return > 0),
        "return_pct": round(momentum_return * 100, 3),
        "component_score": round(momentum_score, 2),
        "weight": 10 if count > 5 else 25,
    })

    total_weight = sum(weight for weight, _ in components)
    score = (
        sum(weight * value for weight, value in components) / total_weight
        if total_weight else None
    )
    return {
        "status": "diagnostic",
        "score": round(min(99.5, max(0.5, float(score))), 1) if score is not None else None,
        "bars": int(count),
        "last_close": round(last, 4),
        "momentum_bars": int(momentum_bars),
        "momentum_return_pct": round(momentum_return * 100, 2),
        "return_14_bars_pct": round(momentum_return * 100, 2) if momentum_bars == 14 else None,
        "checks": checks,
        "method": "continuous_weighted_close_vs_available_SMA_spreads_plus_bounded_momentum_tanh; diagnostic_not_calibrated",
        "calibration": "uncalibrated_diagnostic_not_probability",
    }

def _resample(history: pd.DataFrame, rule: str) -> pd.DataFrame:
    frame = history.copy()
    if "date" in frame.columns:
        date_values = pd.to_numeric(frame["date"], errors="coerce")
        dates = pd.to_datetime(date_values.round().astype("Int64").astype(str), format="%Y%m%d", errors="coerce")
        frame = frame.assign(_date=dates).dropna(subset=["_date"]).set_index("_date")
    elif not isinstance(frame.index, pd.DatetimeIndex):
        return pd.DataFrame()
    for col in ("open", "high", "low", "close", "volume"):
        if col not in frame:
            frame[col] = np.nan
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    out = frame.resample(rule).agg({
        "open": "first", "high": "max", "low": "min",
        "close": "last", "volume": "sum",
    }).dropna(subset=["close"])
    out = out.reset_index()
    out = out.rename(columns={out.columns[0]: "date"})
    return out


def _score_technical_lookbacks(history: pd.DataFrame) -> list[dict]:
    """Diagnostics for chart-history windows, not investment horizons."""
    rows = []
    if history is None or history.empty:
        return [{"lookback": label, "status": "no_history", "score": None}
                for label, _, _, _ in TECHNICAL_LOOKBACK_SPECS]
    for label, rule, minimum, window in TECHNICAL_LOOKBACK_SPECS:
        sampled = history.copy() if rule == "D" else _resample(history, rule)
        sampled = sampled.tail(window)
        interval = "daily" if rule == "D" else "weekly" if rule == "W-FRI" else "monthly"
        if len(sampled) < minimum:
            rows.append({"lookback": label, "status": "insufficient_history",
                         "score": None, "bars": len(sampled), "sampling_interval": interval})
        else:
            rows.append({"lookback": label, "sampling_interval": interval,
                         "window_bars": int(window), **_horizon_score(sampled)})
    return rows


def _score_trade_horizons(history: pd.DataFrame) -> list[dict]:
    """Separate diagnostics for the actual short- and medium-term trading horizons."""
    rows = []
    for key, label, window in TRADE_HORIZON_SPECS:
        sampled = history.tail(window).copy() if isinstance(history, pd.DataFrame) else pd.DataFrame()
        if len(sampled) < min(5, window):
            rows.append({"trade_horizon": key, "label": label,
                         "status": "insufficient_history", "score": None, "bars": len(sampled)})
        else:
            rows.append({"trade_horizon": key, "label": label, "sampling_interval": "daily",
                         "window_bars": window, **_horizon_score(sampled)})
    return rows


def _score_multi_timeframe_structure(history: pd.DataFrame) -> dict:
    """Daily/weekly/monthly alignment diagnostic, never a probability."""
    if history is None or history.empty:
        return {"status": "no_history", "score": None, "timeframes": {}}
    frames = {"daily": history.tail(60).copy(),
              "weekly": _resample(history, "W-FRI").tail(26),
              "monthly": _resample(history, "ME").tail(12)}
    weights = {"daily": 0.40, "weekly": 0.35, "monthly": 0.25}
    timeframes, available = {}, []
    for name, frame in frames.items():
        result = _horizon_score(frame)
        timeframes[name] = result
        if result.get("score") is not None:
            available.append((weights[name], float(result["score"])))
    if not available:
        return {"status": "insufficient_history", "score": None, "timeframes": timeframes}
    total = sum(weight for weight, _ in available)
    values = [value for _, value in available]
    alignment = "aligned_bullish" if min(values) >= 55 else (
        "aligned_bearish" if max(values) <= 45 else "mixed")
    return {"status": "diagnostic",
            "score": round(sum(w * v for w, v in available) / total, 1),
            "alignment": alignment, "available_timeframes": len(available),
            "timeframes": timeframes,
            "calibration": "uncalibrated_diagnostic_not_probability"}


def _draw_candles(ax, frame: pd.DataFrame, title: str, max_bars: int = 180):
    from matplotlib.collections import PolyCollection

    data = frame.tail(max_bars).reset_index(drop=True)
    if data.empty:
        ax.set_title(title + " | داده کافی نیست")
        return

    # Batch all candle bodies into one collection instead of creating hundreds
    # of individual Rectangle patches per panel. This avoids excessive native
    # Matplotlib path/Bezier work during 20 multi-panel investor dashboards.
    highs = pd.to_numeric(data["high"], errors="coerce").to_numpy(dtype=float)
    lows = pd.to_numeric(data["low"], errors="coerce").to_numpy(dtype=float)
    opens = pd.to_numeric(data["open"], errors="coerce").to_numpy(dtype=float)
    closes = pd.to_numeric(data["close"], errors="coerce").to_numpy(dtype=float)
    x = np.arange(len(data), dtype=float)
    ax.vlines(x, lows, highs, linewidth=0.7)

    bodies = []
    facecolors = []
    for i, (o, h, low, close_value) in enumerate(zip(opens, highs, lows, closes)):
        if not all(math.isfinite(value) for value in (o, h, low, close_value)):
            continue
        bottom = min(o, close_value)
        height = max(abs(close_value-o), max(abs(close_value), 1.0)*0.0005)
        top = bottom + height
        bodies.append([
            (i-0.28, bottom), (i-0.28, top),
            (i+0.28, top), (i+0.28, bottom),
        ])
        facecolors.append("C0" if close_value >= o else "none")
    if bodies:
        ax.add_collection(PolyCollection(
            bodies, facecolors=facecolors, edgecolors="C0",
            linewidths=0.45, alpha=0.65,
        ))

    close = pd.to_numeric(data["close"], errors="coerce").to_numpy(dtype=float)
    # Keep the actual close series visible even where historical OHLC fields
    # are incomplete; missing candle bodies must not make a timeframe appear empty.
    ax.plot(x, close, linewidth=0.65, alpha=0.75, label="Close")
    close = pd.Series(close)
    if len(close) >= 20:
        ax.plot(np.arange(len(close)), close.rolling(20).mean(), linewidth=0.9, label="SMA20")
    if len(close) >= 50:
        ax.plot(np.arange(len(close)), close.rolling(50).mean(), linewidth=0.9, label="SMA50")
    if "date" in data.columns and len(data):
        positions = np.linspace(0, len(data)-1, min(6, len(data)), dtype=int)
        labels = []
        for pos in positions:
            value = data.iloc[pos]["date"]
            try:
                if isinstance(value, (int, float, np.integer, np.floating)) or str(value).isdigit():
                    labels.append(pd.to_datetime(str(int(value)), format="%Y%m%d").strftime("%Y-%m"))
                else:
                    labels.append(pd.to_datetime(value).strftime("%Y-%m"))
            except Exception:
                labels.append(str(value)[:10])
        ax.set_xticks(positions)
        ax.set_xticklabels(labels, rotation=25, ha="right", fontsize=7)
    ax.set_title(title, fontsize=9)
    ax.grid(True, alpha=0.2)
    ax.legend(loc="upper left", fontsize=7)


def _render_dashboard(history: pd.DataFrame, candidate: dict, path: Path, technical_windows: list[dict]):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    # Make the Rectangle class available to the helper without relying on pyplot internals.
    import matplotlib.patches
    close = pd.to_numeric(history.get("close"), errors="coerce").dropna()
    if close.empty:
        raise ValueError("No valid close history")
    daily = history.copy()
    weekly = _resample(history, "W-FRI")
    monthly = _resample(history, "ME")
    fig, axes = plt.subplots(2, 2, figsize=(16, 11), constrained_layout=True)
    _draw_candles(axes[0, 0], daily.tail(60), "Short term | 60 daily sessions", 60)
    _draw_candles(axes[0, 1], daily.tail(252), "Medium term | 252 daily sessions", 180)
    _draw_candles(axes[1, 0], weekly.tail(260), "Long term | weekly candles", 180)
    _draw_candles(axes[1, 1], monthly.tail(240), "Long term | monthly candles", 180)

    plan = _obj(candidate.get("trade_plan"))
    levels = [
        ("Breakout retest", plan.get("breakout_retest_zone_low"), plan.get("breakout_retest_zone_high")),
        ("Breakout stop", plan.get("breakout_stop_loss"), plan.get("breakout_stop_loss")),
        ("Breakout target 1", plan.get("breakout_target_1_zone_low"), plan.get("breakout_target_1_zone_high")),
        ("Breakout target 2", plan.get("breakout_target_2_zone_low"), plan.get("breakout_target_2_zone_high")),
        ("Pullback entry", plan.get("pullback_entry_low"), plan.get("pullback_entry_high")),
        ("Pullback stop", plan.get("pullback_stop_loss"), plan.get("pullback_stop_loss")),
        ("Pullback target 1", plan.get("pullback_target_1_zone_low"), plan.get("pullback_target_1_zone_high")),
        ("Pullback target 2", plan.get("pullback_target_2_zone_low"), plan.get("pullback_target_2_zone_high")),
    ]
    ax = axes[0, 0]
    for label, low, high in levels:
        try:
            lo, hi = float(low), float(high)
            if math.isfinite(lo) and math.isfinite(hi) and lo > 0 and hi > 0:
                ax.axhspan(lo, hi, alpha=0.07, label=label)
        except (TypeError, ValueError):
            continue
    # Explicit three-scenario decision map on the short-term panel.
    scenario_lines = [
        ("Bull: target 2", plan.get("breakout_target_2_zone_high"), "--"),
        ("Base: entry midpoint", (
            (float(plan.get("breakout_retest_zone_low")) + float(plan.get("breakout_retest_zone_high"))) / 2
            if plan.get("breakout_retest_zone_low") is not None and plan.get("breakout_retest_zone_high") is not None else None
        ), "-."),
        ("Bear: invalidation", plan.get("breakout_stop_loss"), ":"),
    ]
    for label, value, style in scenario_lines:
        try:
            level = float(value)
            if math.isfinite(level) and level > 0:
                ax.axhline(level, linestyle=style, linewidth=1.1, label=label)
        except (TypeError, ValueError):
            continue
    for label, key in (
        ("Support 20", "support_20"),
        ("Resistance 20", "resistance_20"),
        ("Breakout target 3", "breakout_target_3"),
        ("Pullback target 3", "pullback_target_3"),
    ):
        try:
            level = float(plan.get(key))
            if math.isfinite(level) and level > 0:
                ax.axhline(level, linestyle="--", linewidth=0.8, alpha=0.75, label=label)
        except (TypeError, ValueError):
            continue
    ax.legend(loc="best", fontsize=6, ncol=2)

    # Medium-term panel uses its own 120-session plan and S/R levels.
    horizon_plans = _obj(candidate.get("trade_plan_by_horizon"))
    medium_plan = horizon_plans.get("medium_term_3_6m")
    if isinstance(medium_plan, dict):
        medium_ax = axes[0, 1]
        for label, key in (
            ("120-session support", "support_120"),
            ("120-session resistance", "resistance_120"),
            ("Medium stop", "breakout_stop_loss"),
            ("Medium target 1", "breakout_target_1"),
            ("Medium target 2", "breakout_target_2"),
            ("Medium target 3", "breakout_target_3"),
        ):
            try:
                level = float(medium_plan.get(key))
                if math.isfinite(level) and level > 0:
                    medium_ax.axhline(level, linestyle="--", linewidth=0.8, alpha=0.65, label=label)
            except (TypeError, ValueError):
                continue
        try:
            lo = float(medium_plan.get("breakout_retest_zone_low"))
            hi = float(medium_plan.get("breakout_retest_zone_high"))
            if math.isfinite(lo) and math.isfinite(hi) and 0 < lo <= hi:
                medium_ax.axhspan(lo, hi, alpha=0.06, label="Medium retest zone")
        except (TypeError, ValueError):
            pass
        medium_ax.legend(loc="best", fontsize=6, ncol=2)

    symbol = str(candidate.get("symbol", ""))
    score = candidate.get("score")
    fig.suptitle(f"Technical dashboard | Close {_fmt(close.iloc[-1], 0)} | Score {_fmt(score)} / 100", fontsize=14)
    fig.text(0.5, 0.005, "Long-term corporate-action adjustment has not been independently verified; long history is diagnostic only.", ha="center", fontsize=8)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)

    def valid_ohlc_count(frame):
        if frame is None or frame.empty:
            return 0
        columns = ["open", "high", "low", "close"]
        available = frame.reindex(columns=columns).apply(pd.to_numeric, errors="coerce")
        return int(available.dropna(subset=columns).shape[0])

    return {
        "timeframe_bars": {
            "daily_short": int(len(daily.tail(60))),
            "daily_medium": int(len(daily.tail(252))),
            "weekly": int(len(weekly)),
            "monthly": int(len(monthly)),
        },
        "valid_ohlc_bars": {
            "daily": valid_ohlc_count(daily),
            "weekly": valid_ohlc_count(weekly),
            "monthly": valid_ohlc_count(monthly),
        },
    }


def _paragraph(candidate: dict, technical_windows: list[dict], trade_horizons: list[dict], mtf_structure: dict) -> str:
    symbol = str(candidate.get("symbol", ""))
    patterns = _obj(candidate.get("price_patterns"))
    pa = _obj(candidate.get("price_action"))
    fib = _obj(candidate.get("fibonacci"))
    flow = _obj(candidate.get("money_flow"))
    divergences = _obj(candidate.get("divergences"))
    advanced = _obj(candidate.get("advanced_analysis"))
    fundamental = _obj(candidate.get("fundamental_analysis"))
    plan = _obj(candidate.get("trade_plan"))
    horizon_plans = _obj(candidate.get("trade_plan_by_horizon"))
    volume_audit = _obj(candidate.get("volume_audit"))
    indicator_snapshot = _obj(candidate.get("indicator_snapshot"))
    elliott = patterns.get("elliott") or []
    classical = patterns.get("classical") or []
    structure = (pa.get("market_structure") or {})
    events = structure.get("events") or []
    family_scores = _obj(candidate.get("family_scores"))
    family_labels = {
        "trend": "روند",
        "momentum": "مومنتوم",
        "participation": "مشارکت و حجم",
        "trend_strength": "قدرت روند",
    }
    family_text = "؛ ".join(
        f"{family_labels.get(name, name)}: {_fmt((value or {}).get('score'))}/۱۰۰ "
        f"(وزن {(value or {}).get('weight', 'نامشخص')}، "
        f"{(value or {}).get('components_available', 0)}/{(value or {}).get('components_total', 0)} مؤلفه)"
        for name, value in family_scores.items()
    ) or "جزئیات خانواده امتیاز در دسترس نیست"
    positive_reasons = candidate.get("reasons") if isinstance(candidate.get("reasons"), list) else []
    reasons_text = "؛ ".join(str(x) for x in positive_reasons) or "محرک مثبت قابل اتکایی در فهرست دلایل ثبت نشده"
    weak_families = [
        f"{family_labels.get(name, name)} ({_fmt((value or {}).get('score'))}/۱۰۰)"
        for name, value in family_scores.items()
        if (value or {}).get("score") is not None and float((value or {}).get("score")) < 50
    ]
    weak_family_text = "؛ ".join(weak_families) if weak_families else "خانواده امتیاز ضعیف زیر ۵۰ ثبت نشده"
    unavailable_components = candidate.get("unavailable") if isinstance(candidate.get("unavailable"), list) else []
    unavailable_text = "، ".join(str(x) for x in unavailable_components[:8]) or "ندارد"
    quality_score = candidate.get("signal_quality_score")
    technical_score = candidate.get("score")
    available_points = candidate.get("available_points")
    try:
        quality_coverage = float(available_points) / 100.0
        available_family_values = [
            float((value or {}).get("score"))
            for value in family_scores.values()
            if (value or {}).get("score") is not None
        ]
        quality_confluence = (
            sum(value >= 60 for value in available_family_values) / len(available_family_values)
            if available_family_values else 0.0
        )
        # Reconstruct the documented heuristic when an upstream CSV/merge left
        # the stored quality field blank. Never present it as a probability.
        if quality_score is None or pd.isna(quality_score):
            quality_score = (
                0.60 * float(technical_score)
                + 25.0 * quality_coverage
                + 15.0 * quality_confluence
            )
            if candidate.get("breakout_status") == "failed_upside_breakout":
                quality_score -= 12.0
            quality_score = round(max(0.0, min(100.0, quality_score)), 2)
            candidate["signal_quality_score"] = quality_score
            candidate["signal_quality_label"] = (
                "high_heuristic" if quality_score >= 80
                else "moderate_heuristic" if quality_score >= 65
                else "low_heuristic"
            )
        quality_parts = (
            f"سهم قدرت تکنیکال ۶۰٪={_fmt(float(technical_score) * 0.60, 1)}؛ "
            f"پوشش داده ۲۵٪={_fmt(quality_coverage * 25, 1)}؛ "
            f"هم‌گرایی خانواده‌ها ۱۵٪={_fmt(quality_confluence * 15, 1)}"
        )
        if candidate.get("breakout_status") == "failed_upside_breakout":
            quality_parts += "؛ جریمه شکست ناموفق=۱۲- امتیاز"
        else:
            quality_parts += "؛ جریمه شکست ناموفق اعمال نشده"
    except (TypeError, ValueError):
        quality_parts = "اجزای محاسبه کیفیت سیگنال به‌علت داده ناکافی قابل بازسازی نیست"
    indicator_text = _indicator_interpretation(indicator_snapshot, float(candidate.get("close") or 0))
    live_quote = _obj(candidate.get("live_quote"))
    live_quote_status = live_quote.get("status", "unavailable")
    live_freshness = _obj(live_quote.get("freshness"))
    if live_quote_status == "official_close_only":
        live_quote_text = (
            "فقط قیمت پایانی رسمی در دسترس است و قیمت آخرین معامله معتبر دریافت نشده؛ "
            "قیمت پایانی، قیمت لحظه‌ای محسوب نمی‌شود و تا دریافت قیمت زنده معتبر و تازه، ورود ممنوع است"
        )
    elif live_quote_status == "traded_today":
        live_quote_text = (
            f"قیمت آخرین معامله {_fmt(live_quote.get('last_trade_price'),0)}؛ "
            f"تازگی مظنه {live_freshness.get('status','نامشخص')}؛ "
            f"وضعیت اجرا {candidate.get('live_execution_status','نامشخص')}"
        )
    elif live_quote_status == "no_trade_today":
        live_quote_text = "برای امروز معامله تأییدشده‌ای ثبت نشده؛ قیمت پایانی به‌تنهایی مجوز ورود نیست"
    else:
        live_quote_text = (
            f"قیمت لحظه‌ای معتبر در دسترس نیست؛ وضعیت مظنه {live_quote_status}؛ "
            f"وضعیت اجرا {candidate.get('live_execution_status','نامشخص')}"
        )
    history_horizons = _obj(candidate.get("history_horizons"))
    adjustment_status = history_horizons.get("adjustment_status", "not_verified")
    elliott_diag = patterns.get("elliott_diagnostics") or {}
    integrity = _obj(candidate.get("data_integrity"))
    mtf = _obj(advanced.get("multi_timeframe"))
    risk = _obj(advanced.get("risk"))
    vp = _obj(advanced.get("volume_profile"))
    rs = _obj(advanced.get("relative_strength"))
    benchmark_rows = rs.get("benchmarks") or {}
    rs_parts = []
    for benchmark_name, benchmark in benchmark_rows.items():
        windows = (benchmark or {}).get("windows") or {}
        excess = (windows.get("60") or {}).get("excess_return_pct")
        if excess is not None:
            rs_parts.append(f"{benchmark_name} مازاد بازده ۶۰روزه {_fmt(excess,2)}٪")
    divergence_signals = divergences.get("signals") or []
    divergence_text = "، ".join(f"{x.get('name')} روی {x.get('oscillator')} ({x.get('bars_since_confirmation')} جلسه قبل)" for x in divergence_signals) or "واگرایی تأییدشده اخیر ثبت نشده"
    confirmed = [x for x in classical if x.get("status") == "confirmed"]
    active_elliott = [x for x in elliott if x.get("status") in {"forming", "confirmed_candidate", "completed_unconfirmed"}]
    fib_levels = fib.get("retracements") or []
    fib_text = "، ".join(f"{_fmt(x.get('ratio')*100,1)}٪: {_fmt(x.get('level'),0)}" for x in fib_levels[:3]) or "همگرایی معتبر ثبت نشده"
    lookback_text = "؛ ".join(
        f"{x['lookback']} ({x.get('sampling_interval','نامشخص')})={_fmt(x.get('score'))}/۱۰۰"
        if x.get("score") is not None else f"{x['lookback']}=داده ناکافی"
        for x in technical_windows
    )
    trade_horizon_text = "؛ ".join(
        f"{x['label']}={_fmt(x.get('score'))}/۱۰۰" if x.get("score") is not None
        else f"{x['label']}=داده ناکافی" for x in trade_horizons
    )
    mtf_text = (f"امتیاز ساختار چندتایم‌فریمی {_fmt(mtf_structure.get('score'))}/۱۰۰، "
                f"هم‌جهتی {mtf_structure.get('alignment','نامشخص')}"
                if mtf_structure.get("score") is not None else "ساختار چندتایم‌فریمی: داده ناکافی")
    if active_elliott:
        wave_text = "؛ ".join(
            f"{x.get('name')} ({x.get('status')}, اطمینان الگوریتمی {int(float(x.get('confidence',0))*100)}٪، ماشه {_fmt(x.get('trigger'),0)}، ابطال {_fmt(x.get('invalidation'),0)})"
            for x in active_elliott
        )
    else:
        wave_text = "در آخرین سوینگ‌ها شمارش موج ایمپالس معتبر شناسایی نشده؛ بنابراین موج ۱ تا ۵ یا اصلاح A-B-C به‌صورت قطعی نسبت داده نمی‌شود"
    classical_text = "، ".join(f"{x.get('name')} ({x.get('status')})" for x in classical) or "الگوی کلاسیک معتبر ثبت نشده"
    pa_text = "، ".join(x.get("name", "") for x in events) or structure.get("trend", "نامشخص")
    fundamentals_text = (
        f"امتیاز بنیادی {_fmt(fundamental.get('score'),0)}، وضعیت {fundamental.get('status')}"
        if fundamental else "تحلیل بنیادی/کدال در این اجرا اعمال نشده"
    )
    def _plan_brief(label, horizon_plan, support_key, resistance_key):
        if not isinstance(horizon_plan, dict):
            return f"{label}: داده کافی برای برنامه مستقل وجود ندارد"
        return (
            f"{label}: ورود پولبک {_fmt(horizon_plan.get('pullback_entry_low'),0)} تا {_fmt(horizon_plan.get('pullback_entry_high'),0)}؛ "
            f"حدضرر {_fmt(horizon_plan.get('pullback_stop_loss'),0)}؛ "
            f"اهداف پولبک {_fmt(horizon_plan.get('pullback_target_1'),0)}/{_fmt(horizon_plan.get('pullback_target_2'),0)}/{_fmt(horizon_plan.get('pullback_target_3'),0)}؛ "
            f"RR پولبک {_fmt(horizon_plan.get('pullback_reward_risk_target_1'),2)}/{_fmt(horizon_plan.get('pullback_reward_risk_target_2'),2)}/{_fmt(horizon_plan.get('pullback_reward_risk_target_3'),2)}؛ "
            f"شکست ماشه {_fmt(horizon_plan.get('breakout_trigger'),0)}، بازآزمایی {_fmt(horizon_plan.get('breakout_retest_zone_low'),0)} تا {_fmt(horizon_plan.get('breakout_retest_zone_high'),0)}، "
            f"حدضرر {_fmt(horizon_plan.get('breakout_stop_loss'),0)}، اهداف {_fmt(horizon_plan.get('breakout_target_1'),0)}/{_fmt(horizon_plan.get('breakout_target_2'),0)}/{_fmt(horizon_plan.get('breakout_target_3'),0)}؛ "
            f"کف/سقف دامنه {_fmt(horizon_plan.get(support_key),0)}/{_fmt(horizon_plan.get(resistance_key),0)} (مرجع دامنه، نه الزاماً حمایت/مقاومت نزدیک قیمت)"
        )
    horizon_plan_text = "؛ ".join((
        _plan_brief("برنامه افق ۱ تا ۲ هفته", horizon_plans.get("short_term_1_2w"), "support_20", "resistance_20"),
        _plan_brief("برنامه افق ۳ تا ۶ ماه", horizon_plans.get("medium_term_3_6m"), "support_120", "resistance_120"),
    ))
    if volume_audit:
        volume_audit_text = (
            f"ممیزی معاملات: وضعیت {candidate.get('volume_audit_status','نامشخص')}؛ "
            f"ردیف خام {volume_audit.get('source_rows','ناموجود')}؛ معاملات معتبر {volume_audit.get('valid_rows','ناموجود')}؛ "
            f"ابطالی {volume_audit.get('canceled_rows','ناموجود')}؛ وضعیت نامعلوم {volume_audit.get('unknown_status_rows','ناموجود')}؛ "
            f"تکراری دقیق {volume_audit.get('exact_duplicate_rows','ناموجود')}؛ "
            f"حجم معتبر {_fmt(volume_audit.get('valid_volume'),0)} از حجم روزانه {_fmt(volume_audit.get('daily_volume'),0)}؛ "
            f"تطبیق کامل {volume_audit.get('volume_complete',False)}"
        )
    else:
        volume_audit_text = f"ممیزی معاملات: {candidate.get('volume_audit_status','نامشخص')}؛ جزئیات ردیف معاملات در دسترس نیست"
    trade_text = (
        f"وضعیت اجرایی برنامه: {_trade_plan_execution_status(plan)}؛ پلن پولبک: وضعیت {plan.get('pullback_entry_status','نامشخص')}؛ ورود {_fmt(plan.get('pullback_entry_low'),0)} تا {_fmt(plan.get('pullback_entry_high'),0)}؛ "
        f"حد ضرر {_fmt(plan.get('pullback_stop_loss'),0)}؛ هدف۱ {_fmt(plan.get('pullback_target_1_zone_low'),0)} تا {_fmt(plan.get('pullback_target_1_zone_high'),0)} "
        f"(RR={_fmt(plan.get('pullback_reward_risk_target_1'),2)})؛ هدف۲ {_fmt(plan.get('pullback_target_2_zone_low'),0)} تا {_fmt(plan.get('pullback_target_2_zone_high'),0)} "
        f"(RR={_fmt(plan.get('pullback_reward_risk_target_2'),2)})؛ هدف۳ {_fmt(plan.get('pullback_target_3'),0)} (RR={_fmt(plan.get('pullback_reward_risk_target_3'),2)}). "
        f"پلن شکست: وضعیت {plan.get('breakout_status','نامشخص')}؛ ماشه {_fmt(plan.get('breakout_trigger'),0)}؛ بازآزمایی {_fmt(plan.get('breakout_retest_zone_low'),0)} تا {_fmt(plan.get('breakout_retest_zone_high'),0)}؛ "
        f"حد ضرر {_fmt(plan.get('breakout_stop_loss'),0)}؛ هدف۱ {_fmt(plan.get('breakout_target_1_zone_low'),0)} تا {_fmt(plan.get('breakout_target_1_zone_high'),0)} "
        f"(RR={_fmt(plan.get('breakout_reward_risk_target_1'),2)})؛ هدف۲ {_fmt(plan.get('breakout_target_2_zone_low'),0)} تا {_fmt(plan.get('breakout_target_2_zone_high'),0)} "
        f"(RR={_fmt(plan.get('breakout_reward_risk_target_2'),2)})؛ هدف۳ {_fmt(plan.get('breakout_target_3'),0)} (RR={_fmt(plan.get('breakout_reward_risk_target_3'),2)}). "
        f"کف/سقف دامنه ۲۰ جلسه‌ای {_fmt(plan.get('support_20'),0)}/{_fmt(plan.get('resistance_20'),0)} (مرجع دامنه، نه الزاماً حمایت/مقاومت نزدیک قیمت)؛ ATR14 {_fmt(plan.get('atr_14'),1)}؛ "
        "حجم مجاز با ریسک یک‌درصدی = سرمایه×۰٫۰۱ تقسیم بر فاصله ورود تا حد ضرر؛ خروج پله‌ای ۴۰/۳۰/۳۰"
    ) if plan else "برنامه معامله معتبر موجود نیست؛ ورود ممنوع تا محاسبه و تأیید مجدد"
    trade_text += ". " + horizon_plan_text
    return (
        f"**{symbol}** با قیمت پایانی {_fmt(candidate.get('close'),0)}، امتیاز تکنیکال **{_fmt(candidate.get('score'))}/۱۰۰** "
        f"(رتبه {candidate.get('rank','—')}) و امتیاز کیفیت سیگنال **{_fmt(quality_score)} از ۱۰۰** "
        f"با برچسب {candidate.get('signal_quality_label','نامشخص')} ارزیابی شده است. "
        f"وضعیت قیمت و امکان اجرا: {live_quote_text}. "
        f"منطق کیفیت سیگنال: {quality_parts}. این امتیاز یک شاخص ابتکاریِ قدرت، پوشش داده و هم‌گرایی است و احتمال موفقیت معامله نیست. "
        f"دلایل مثبت ثبت‌شده در امتیاز تکنیکال: {reasons_text}. "
        f"خانواده‌های ضعیف‌تر: {weak_family_text}. مؤلفه‌های فاقد داده: {unavailable_text}. "
        f"تفسیر اندیکاتورهای روز آخر: {indicator_text}. ساختار پرایس‌اکشن {structure.get('trend','نامشخص')} است؛ "
        f"رویدادها: {pa_text}. الگوهای کلاسیک: {classical_text}. موج‌شماری الیوت: {wave_text}؛ وضعیت ممیزی الیوت {elliott_diag.get('status','not_reported')}. "
        f"سطوح فیبوناچی اصلاحی: {fib_text}. اجزای امتیاز تکنیکال (روند/مومنتوم/مشارکت/قدرت روند): {family_text}. " +
        f"امتیاز ترکیبی {_fmt(candidate.get('composite_score'))} با پوشش {_fmt(candidate.get('composite_coverage_pct'))}٪. " +
        f"امتیاز افق‌های معاملاتی: {trade_horizon_text}. {mtf_text}. "
        f"پنجره‌های بررسی نمودار/بازه تاریخی (نه افق سرمایه‌گذاری): {lookback_text}. "
        f"وضعیت تعدیل تاریخچه: {adjustment_status}. "
        f"{trade_text}. سناریوی صعودی: تثبیت بالای ماشه و پولبک موفق تا هدف‌ها؛ سناریوی پایه: انتظار برای ورود در محدوده بازآزمایی و عدم تعقیب قیمت؛ سناریوی نزولی: شکست حد ابطال و خروج. " +
        f"{fundamentals_text}. وضعیت جریان پول: {flow.get('status','در دسترس نیست')}. "
        f"سلامت داده: {volume_audit_text}. " +
        f"تطبیق معاملات معتبر، ابطالی، نامعلوم و ردیف‌های تکراری فقط برای ۳۰ نماد برتر اولیه انجام شده است؛ سایر نمادها تا زمان ممیزی حجم واجد شرایط فهرست ورود نیستند. معاملات بلوکی جداگانه ارزیابی نشده‌اند و با حجم عادی ادغام نمی‌شوند. تحلیل بنیادی/کدال نیز تا دریافت صورت‌های مالی قابل مقایسه غیرفعال است. سطوح معاملاتی مشروط‌اند و پیش از سفارش باید نقدشوندگی و وضعیت جاری نماد دوباره بررسی شود."
    )


def _render_investor_pdf(root: Path, candidates: list[dict], paragraphs: list[str], charts: list[dict]) -> Path:
    """Create a standalone Persian PDF with shaped RTL text and the selected charts."""
    import re
    import arabic_reshaper
    from bidi.algorithm import get_display
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT, TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Image, PageBreak, KeepTogether,
    )
    from xml.sax.saxutils import escape

    font_candidates = (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"),
        Path("/usr/share/fonts/truetype/freefont/FreeSans.ttf"),
    )
    font_path = next((path for path in font_candidates if path.is_file()), None)
    if font_path is None:
        raise FileNotFoundError("No supported Persian-capable TTF font found on runner.")
    bold_candidates = (
        font_path.with_name("DejaVuSans-Bold.ttf"),
        font_path.with_name("NotoSansArabic-Bold.ttf"),
        font_path.with_name("FreeSansBold.ttf"),
    )
    bold_path = next((path for path in bold_candidates if path.is_file()), font_path)
    pdfmetrics.registerFont(TTFont("InvestorPersian", str(font_path)))
    pdfmetrics.registerFont(TTFont("InvestorPersianBold", str(bold_path)))

    def rtl(value):
        plain = re.sub(r"\*\*(.*?)\*\*", r"\1", str(value))
        plain = escape(plain.replace("`", ""))
        return get_display(arabic_reshaper.reshape(plain))

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "InvestorTitleFA", parent=styles["Title"], fontName="InvestorPersianBold",
        fontSize=17, leading=24, alignment=TA_CENTER, textColor=colors.HexColor("#18324A"),
        spaceAfter=12,
    )
    heading_style = ParagraphStyle(
        "InvestorHeadingFA", parent=styles["Heading2"], fontName="InvestorPersianBold",
        fontSize=13, leading=19, alignment=TA_RIGHT, textColor=colors.HexColor("#18324A"),
        spaceBefore=8, spaceAfter=8,
    )
    body_style = ParagraphStyle(
        "InvestorBodyFA", parent=styles["BodyText"], fontName="InvestorPersian",
        fontSize=9, leading=15, alignment=TA_RIGHT, spaceAfter=8,
    )
    note_style = ParagraphStyle(
        "InvestorNoteFA", parent=body_style, fontSize=8, leading=13,
        textColor=colors.HexColor("#555555"),
    )

    output = root / "investor_report_fa.pdf"
    doc = SimpleDocTemplate(
        str(output), pagesize=A4, rightMargin=1.6 * cm, leftMargin=1.6 * cm,
        topMargin=1.5 * cm, bottomMargin=1.5 * cm,
        title="گزارش تحلیلی سرمایه‌گذار بورس تهران",
        author="Tehran Stock Scanner",
    )
    story = [
        Paragraph(rtl("گزارش تحلیلی سرمایه‌گذار — بورس تهران"), title_style),
        Paragraph(rtl(f"تعداد نمادهای منتخب: {len(candidates)}"), body_style),
        Paragraph(rtl(
            "این گزارش بر پایه آخرین داده‌های دریافت‌شده در اجرای اسکنر تهیه شده است. "
            "امتیازهای تکنیکال و کیفیت سیگنال، شاخص‌های تشخیصی و غیرکالیبره‌اند و "
            "احتمال آماری سود یا توصیه قطعی خرید محسوب نمی‌شوند. ورود فقط پس از "
            "تأیید شرایط معاملاتی، نقدشوندگی و حد ضرر معتبر بررسی شود."
        ), note_style),
        Spacer(1, 0.25 * cm),
    ]
    chart_by_symbol = {str(item.get("symbol", "")): item for item in charts}
    for index, (candidate, paragraph_text) in enumerate(zip(candidates, paragraphs), start=1):
        if index > 1:
            story.append(PageBreak())
        symbol = str(candidate.get("symbol", ""))
        story.append(Paragraph(rtl(f"رتبه {candidate.get('rank', index)} — {symbol}"), heading_style))
        story.append(Paragraph(rtl(paragraph_text), body_style))
        chart = chart_by_symbol.get(symbol, {})
        chart_path = root / str(chart.get("path", ""))
        if chart_path.is_file():
            story.append(Spacer(1, 0.15 * cm))
            story.append(Image(str(chart_path), width=16.8 * cm, height=9.8 * cm, kind="proportional"))
        else:
            story.append(Paragraph(rtl("نمودار این نماد در این اجرا تولید نشده است."), note_style))
    doc.build(story)
    if not output.is_file() or output.stat().st_size < 1000:
        raise RuntimeError("Persian investor PDF was not created or is unexpectedly small.")
    return output


def generate_investor_pack(scored: pd.DataFrame, history_cache: dict, report_dir: str | Path) -> dict:
    """Write an investor-facing Markdown, JSON, CSV and one clear chart per top candidate."""
    root = Path(report_dir)
    root.mkdir(parents=True, exist_ok=True)
    ranked = scored.copy() if isinstance(scored, pd.DataFrame) else pd.DataFrame()
    if not ranked.empty:
        for column in ("score", "composite_score", "composite_coverage_pct", "available_points", "median_turnover_20d"):
            if column not in ranked.columns:
                ranked[column] = np.nan
            ranked[column] = pd.to_numeric(ranked[column], errors="coerce")
        # Match the canonical top-20 candidate list: composite score first,
        # then composite coverage, evidence coverage, and median turnover.
        ranked["_investor_rank_score"] = ranked["composite_score"].fillna(ranked["score"])
        sort_columns = ["_investor_rank_score", "composite_coverage_pct", "available_points", "median_turnover_20d"]
        ranked = ranked.sort_values(sort_columns, ascending=[False] * len(sort_columns), kind="stable")
    candidates = ranked.head(20).to_dict("records") if not ranked.empty else []
    lookback_rows, trade_horizon_rows, mtf_rows, trade_rows, paragraphs, charts, errors, indicator_rows, chart_missing = [], [], [], [], [], [], [], [], []
    for position, candidate in enumerate(candidates, start=1):
        candidate = dict(candidate)
        # Assign ranks after canonical composite-score sorting above.
        candidate["rank"] = position
        symbol = str(candidate.get("symbol", ""))
        code = str(candidate.get("ins_code", "")).strip()
        history = history_cache.get(code)
        # Some upstream ranking joins can leave close blank even though the
        # validated OHLC history is present. Use the actual latest history close.
        if isinstance(history, pd.DataFrame) and not history.empty:
            history_close = pd.to_numeric(history.get("close"), errors="coerce").dropna()
            current_close = candidate.get("close")
            try:
                current_close_valid = current_close is not None and math.isfinite(float(current_close)) and float(current_close) > 0
            except (TypeError, ValueError):
                current_close_valid = False
            if not current_close_valid and not history_close.empty:
                candidate["close"] = float(history_close.iloc[-1])
        indicator_snapshot = _indicator_snapshot(history) if isinstance(history, pd.DataFrame) else {}
        candidate["indicator_snapshot"] = indicator_snapshot
        for field, value in indicator_snapshot.items():
            indicator_rows.append({"symbol": symbol, "ins_code": code, "indicator": field,
                                   "label": INDICATOR_LABELS.get(field, field), "value": value})
        technical_windows = _score_technical_lookbacks(history) if isinstance(history, pd.DataFrame) else [
            {"lookback": label, "status": "no_history", "score": None}
            for label, _, _, _ in TECHNICAL_LOOKBACK_SPECS
        ]
        trade_horizons = _score_trade_horizons(history)
        mtf_structure = _score_multi_timeframe_structure(history)
        for row in technical_windows:
            lookback_rows.append({"symbol": symbol, "ins_code": code, **row})
        for row in trade_horizons:
            trade_horizon_rows.append({"symbol": symbol, "ins_code": code, **row})
        mtf_rows.append({"symbol": symbol, "ins_code": code, **mtf_structure})
        paragraphs.append(_paragraph(candidate, technical_windows, trade_horizons, mtf_structure))
        plan = _obj(candidate.get("trade_plan"))
        horizon_plans = _obj(candidate.get("trade_plan_by_horizon"))
        volume_audit = _obj(candidate.get("volume_audit"))
        trade_rows.append({
            "rank": candidate.get("rank"), "symbol": symbol, "close": candidate.get("close"),
            "technical_score": candidate.get("score"), "signal_quality_score": candidate.get("signal_quality_score"),
            "entry_low": plan.get("breakout_retest_zone_low"), "entry_high": plan.get("breakout_retest_zone_high"),
            "breakout_trigger": plan.get("breakout_trigger"), "stop_loss": plan.get("breakout_stop_loss"),
            "target1_low": plan.get("breakout_target_1_zone_low"), "target1_high": plan.get("breakout_target_1_zone_high"),
            "target2_low": plan.get("breakout_target_2_zone_low"), "target2_high": plan.get("breakout_target_2_zone_high"),
            "target3": plan.get("breakout_target_3"),
            "rr_target1": plan.get("breakout_reward_risk_target_1"), "rr_target2": plan.get("breakout_reward_risk_target_2"),
            "rr_target3": plan.get("breakout_reward_risk_target_3"),
            "pullback_entry_low": plan.get("pullback_entry_low"), "pullback_entry_high": plan.get("pullback_entry_high"),
            "pullback_stop_loss": plan.get("pullback_stop_loss"),
            "pullback_target1": plan.get("pullback_target_1"), "pullback_target2": plan.get("pullback_target_2"),
            "pullback_target3": plan.get("pullback_target_3"),
            "pullback_rr_target1": plan.get("pullback_reward_risk_target_1"),
            "pullback_rr_target2": plan.get("pullback_reward_risk_target_2"),
            "pullback_rr_target3": plan.get("pullback_reward_risk_target_3"),
            "short_term_plan": json.dumps(horizon_plans.get("short_term_1_2w"), ensure_ascii=False) if horizon_plans.get("short_term_1_2w") else None,
            "medium_term_plan": json.dumps(horizon_plans.get("medium_term_3_6m"), ensure_ascii=False) if horizon_plans.get("medium_term_3_6m") else None,
            "canceled_rows": volume_audit.get("canceled_rows"),
            "unknown_status_rows": volume_audit.get("unknown_status_rows"),
            "valid_volume": volume_audit.get("valid_volume"),
            "daily_volume": volume_audit.get("daily_volume"),
            "support20": plan.get("support_20"), "resistance20": plan.get("resistance_20"),
            "atr14": plan.get("atr_14"), "entry_status": plan.get("pullback_entry_status"),
            "breakout_status": plan.get("breakout_status", "unavailable"),
            "execution_status": _trade_plan_execution_status(plan),
            "risk_budget_formula": "capital * 0.01 / (entry_price - stop_loss)",
            "volume_audit_status": candidate.get("volume_audit_status"),
         })
        if isinstance(history, pd.DataFrame) and not history.empty:
            chart_path = root / "investor_charts" / f"{code}.png"
            try:
                dashboard_diagnostics = _render_dashboard(history, candidate, chart_path, technical_windows)
                file_validation = validate_png_file(chart_path)
                charts.append({"symbol": symbol, "path": str(chart_path.relative_to(root)),
                               "file_validation": file_validation,
                               **dashboard_diagnostics})
            except Exception as exc:
                errors.append({"symbol": symbol, "error": f"{type(exc).__name__}: {exc}"})
        else:
            chart_missing.append({"symbol": symbol, "ins_code": code, "reason": "indicator_history_not_retained_or_unavailable"})
    pd.DataFrame(lookback_rows).to_csv(root / "investor_technical_lookbacks.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(trade_horizon_rows).to_csv(root / "investor_trade_horizon_scores.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(mtf_rows).to_csv(root / "investor_multi_timeframe_structure.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(indicator_rows).to_csv(root / "investor_indicator_values.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(trade_rows).to_csv(root / "investor_trade_plans.csv", index=False, encoding="utf-8-sig")
    chart_by_symbol = {str(item.get("symbol", "")): item for item in charts}
    report_sections = []
    for position, (candidate, paragraph) in enumerate(zip(candidates, paragraphs), start=1):
        symbol = str(candidate.get("symbol", ""))
        chart = chart_by_symbol.get(symbol)
        section = f"## رتبه {candidate.get('rank') or position}: {symbol}\n\n{paragraph}"
        if chart and chart.get("path"):
            section += f"\n\n![نمودار چندبازه‌ای {symbol}]({chart['path']})"
        else:
            section += "\n\nنمودار این نماد در این اجرا تولید نشد؛ علت در investor_report.json ثبت شده است."
        report_sections.append(section)
    (root / "investor_stock_paragraphs.md").write_text(
        "# گزارش تحلیلی نمادهای منتخب بورس تهران\n\n"
        "تاریخ داده مطابق آخرین تاریخ هر نماد در خروجی اسکنر است. امتیازها تشخیصی‌اند و احتمال موفقیت نیستند. بازه‌های ۱ هفته تا ۲۰ سال، پنجره بررسی نمودارند و افق سرمایه‌گذاری محسوب نمی‌شوند. نمودار هر نماد بلافاصله پس از تحلیل آن درج شده است.\n\n"
        + ( "\n\n---\n\n" ).join(report_sections),
        encoding="utf-8",
    )
    payload = {
        "candidate_count": len(candidates),
        "chart_package_type": "investor_top20_ohlc_dashboards",
        "chart_directory": "investor_charts/",
        "trade_plan_horizons": ["short_term_1_2w", "medium_term_3_6m"],
        "technical_lookback_labels": [x[0] for x in TECHNICAL_LOOKBACK_SPECS],
        "trade_horizons": [{"key": x[0], "label": x[1], "daily_bars": x[2]} for x in TRADE_HORIZON_SPECS],
        "multi_timeframe_structure_file": "investor_multi_timeframe_structure.csv",
        "trade_horizon_scores_file": "investor_trade_horizon_scores.csv",
        "technical_lookbacks_file": "investor_technical_lookbacks.csv",
        "indicator_values_file": "investor_indicator_values.csv",
        "indicator_fields": INDICATOR_FIELDS,
        "paragraphs": paragraphs,
        "charts": charts,
        "charts_validated": sum(1 for item in charts if item.get("file_validation", {}).get("valid")),
        "charts_expected": len(candidates),
        "chart_missing": chart_missing,
        "chart_errors": errors,
        "scoring_note": "Technical lookback scores describe chart-history windows only. Separate short-term (1-2 weeks) and medium-term (3-6 months) trading-horizon diagnostics are provided; all are uncalibrated diagnostics, not probabilities.",
        "elliott_note": "No Elliott count is forced; absent valid count is reported explicitly.",
        "limitations": [
            "Corporate-action adjustment remains unverified for long historical comparisons.",
            "Fundamental and Codal analysis is intentionally deferred to a later development phase.",
            "Canceled/unknown trade rows are reconciled for the expanded shortlist; block-trade assessment remains separate and is not inferred from regular trade rows.",
            "Risk/reward references are conditional and not executable orders until entry confirmation.",
            "Walk-forward backtesting is not executed in this scan; the research module exists but has not yet been integrated into the investor report.",
        ],
    }
    pdf_status = "unavailable"
    pdf_file = None
    pdf_error = None
    try:
        pdf_file = _render_investor_pdf(root, candidates, paragraphs, charts)
        pdf_status = "generated"
    except Exception as exc:
        # A PDF/font failure must never invalidate the market scan itself.
        pdf_error = f"{type(exc).__name__}: {exc}"
    payload["pdf_status"] = pdf_status
    payload["pdf_file"] = pdf_file.name if pdf_file else None
    payload["pdf_error"] = pdf_error
    (root / "investor_report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return {
        "candidate_count": len(candidates),
        "paragraphs_file": str(root / "investor_stock_paragraphs.md"),
        "technical_lookbacks_file": str(root / "investor_technical_lookbacks.csv"),
        "trade_horizon_scores_file": str(root / "investor_trade_horizon_scores.csv"),
        "multi_timeframe_structure_file": str(root / "investor_multi_timeframe_structure.csv"),
        "indicator_values_file": str(root / "investor_indicator_values.csv"),
        "indicator_fields_per_symbol": len(INDICATOR_FIELDS),
        "indicator_values_rows": len(indicator_rows),
        "trade_plans_file": str(root / "investor_trade_plans.csv"),
        "json_file": str(root / "investor_report.json"),
        "pdf_file": str(pdf_file) if pdf_file else None,
        "pdf_status": pdf_status,
        "pdf_error": pdf_error,
        "chart_package_type": "investor_top20_ohlc_dashboards",
        "chart_directory": str(root / "investor_charts"),
        "charts_generated": len(charts),
        "charts_validated": sum(1 for item in charts if item.get("file_validation", {}).get("valid")),
        "charts_expected": len(candidates),
        "charts_missing": len(chart_missing),
        "charts_failed": len(errors),
        "chart_errors": errors,
    }
