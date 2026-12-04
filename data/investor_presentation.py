"""Investor-facing technical report and multi-horizon chart pack.

Scores and wave labels are transparent diagnostics, not calibrated probabilities.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

import struct

PNG_SIGNATURE = bytes([137, 80, 78, 71, 13, 10, 26, 10])


def validate_png_file(path: str | Path) -> dict:
    """Validate a generated PNG signature, IHDR dimensions and non-empty payload."""
    target = Path(path)
    try:
        size = target.stat().st_size
        with target.open("rb") as handle:
            header = handle.read(24)
        if len(header) < 24 or header[:8] != PNG_SIGNATURE or header[12:16] != b"IHDR":
            return {"valid": False, "error": "invalid_png_header", "size_bytes": size}
        width, height = struct.unpack(">II", header[16:24])
        valid = size > 24 and width > 0 and height > 0
        return {"valid": valid, "width": width, "height": height, "size_bytes": size,
                "error": None if valid else "invalid_png_dimensions_or_payload"}
    except OSError as exc:
        return {"valid": False, "error": f"{type(exc).__name__}: {exc}", "size_bytes": 0}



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


def _safe_horizon_plan(value):
    """Do not expose stale pullback levels unless the scenario is available."""
    if not isinstance(value, dict):
        return {}
    plan = dict(value)
    if plan.get("pullback_entry_status") != "available":
        for key in (
            "pullback_entry_low", "pullback_entry_high", "pullback_stop_loss",
            "pullback_target_1", "pullback_target_1_zone_low",
            "pullback_target_1_zone_high", "pullback_target_2",
            "pullback_target_2_zone_low", "pullback_target_2_zone_high",
            "pullback_target_3", "pullback_risk_per_share",
            "pullback_reward_risk_target_1", "pullback_reward_risk_target_2",
            "pullback_reward_risk_target_3",
        ):
            plan[key] = None
    return plan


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
        component_score = 50.0 + 50.0 * float(np.tanh(spread / scale))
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
    momentum_score = 50.0 + 50.0 * float(np.tanh(momentum_return / momentum_scale))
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

    horizon_plans = _obj(candidate.get("trade_plan_by_horizon"))
    plan = horizon_plans.get("short_term_1_2w")
    plan = plan if isinstance(plan, dict) else {}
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
        ("Bull: target 3", plan.get("breakout_target_3"), "--"),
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
        ("Pullback target 3", "pullback_target_3"),
    ):
        if key == "pullback_target_3" and plan.get("pullback_entry_status") != "available":
            continue
        try:
            level = float(plan.get(key))
            if math.isfinite(level) and level > 0:
                ax.axhline(level, linestyle="--", linewidth=0.8, alpha=0.75, label=label)
        except (TypeError, ValueError):
            continue
    ax.legend(loc="best", fontsize=6, ncol=2)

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
    raw_horizon_plans = _obj(candidate.get("trade_plan_by_horizon"))
    horizon_plans = {
        key: _safe_horizon_plan(value)
        for key, value in raw_horizon_plans.items()
    }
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
        pullback_status = horizon_plan.get("pullback_entry_status", "unavailable")
        if pullback_status == "available":
            pullback_text = (
                f"پولبک {_fmt(horizon_plan.get('pullback_entry_low'),0)} تا {_fmt(horizon_plan.get('pullback_entry_high'),0)}؛ "
                f"حدضرر {_fmt(horizon_plan.get('pullback_stop_loss'),0)}؛ "
                f"اهداف پولبک {_fmt(horizon_plan.get('pullback_target_1'),0)}/{_fmt(horizon_plan.get('pullback_target_2'),0)}/{_fmt(horizon_plan.get('pullback_target_3'),0)}؛ "
                f"RR پولبک {_fmt(horizon_plan.get('pullback_reward_risk_target_1'),2)}/{_fmt(horizon_plan.get('pullback_reward_risk_target_2'),2)}/{_fmt(horizon_plan.get('pullback_reward_risk_target_3'),2)}"
            )
        else:
            pullback_text = f"پولبک در دسترس نیست ({pullback_status})؛ هیچ ورود/حدضرر/هدف پولبکی صادر نشده"
        return (
            f"{label}: {pullback_text}؛ "
            f"شکست ({horizon_plan.get('breakout_status','unavailable')}) {_fmt(horizon_plan.get('breakout_trigger'),0)}؛ "
            f"بازآزمایی {_fmt(horizon_plan.get('breakout_retest_zone_low'),0)}–{_fmt(horizon_plan.get('breakout_retest_zone_high'),0)}؛ "
            f"حدضرر شکست {_fmt(horizon_plan.get('breakout_stop_loss'),0)}؛ "
            f"اهداف شکست {_fmt(horizon_plan.get('breakout_target_1'),0)}/{_fmt(horizon_plan.get('breakout_target_2'),0)}/{_fmt(horizon_plan.get('breakout_target_3'),0)}؛ "
            f"RR شکست {_fmt(horizon_plan.get('breakout_reward_risk_target_1'),2)}/{_fmt(horizon_plan.get('breakout_reward_risk_target_2'),2)}/{_fmt(horizon_plan.get('breakout_reward_risk_target_3'),2)}؛ "
            f"حمایت/مقاومت {_fmt(horizon_plan.get(support_key),0)}/{_fmt(horizon_plan.get(resistance_key),0)}"
        )
    horizon_plan_text = "؛ ".join((
        _plan_brief("برنامه ۱ تا ۲ هفته", horizon_plans.get("short_term_1_2w"), "support_20", "resistance_20"),
        _plan_brief("برنامه ۳ تا ۶ ماه", horizon_plans.get("medium_term_3_6m"), "support_120", "resistance_120"),
    ))
    if volume_audit:
        volume_audit_text = (
            f"ممیزی معاملات وضعیت {candidate.get('volume_audit_status','نامشخص')}؛ "
            f"ردیف خام {volume_audit.get('source_rows','ناموجود')}؛ معتبر {volume_audit.get('valid_rows','ناموجود')}؛ "
            f"ابطالی {volume_audit.get('canceled_rows','ناموجود')}؛ نامعلوم {volume_audit.get('unknown_status_rows','ناموجود')}؛ "
            f"تکراری {volume_audit.get('exact_duplicate_rows','ناموجود')}؛ "
            f"حجم معتبر {_fmt(volume_audit.get('valid_volume'),0)} از حجم روزانه {_fmt(volume_audit.get('daily_volume'),0)}؛ "
            f"گروه‌های تعارض شناسه معامله {volume_audit.get('ntran_collision_groups',0)}؛ "
            f"اختلاف حجم {_fmt(volume_audit.get('difference'),0)}؛ "
            f"تطبیق حجم دقیق {volume_audit.get('valid_volume_matches_daily',False)}؛ "
            f"ممیزی کامل {volume_audit.get('volume_complete',False)}"
        )
    else:
        volume_audit_text = f"ممیزی معاملات {candidate.get('volume_audit_status','نامشخص')}؛ جزئیات ردیف‌ها موجود نیست"
    # Only independently generated horizon plans are presented as actionable
    # references; legacy shared entry/stop/target levels are never promoted.
    # Structural support/resistance may still be shown as context, clearly
    # separated from any actionable entry scenario.
    structural_context = ""
    if plan:
        structural_context = (
            f"؛ حمایت ۲۰جلسه‌ای {_fmt(plan.get('support_20'),0)} و مقاومت ۲۰جلسه‌ای "
            f"{_fmt(plan.get('resistance_20'),0)} (صرفاً زمینه ساختاری، نه نقطه ورود)"
        )
    experimental = _obj(advanced.get("signal_quality_experimental"))
    vcp = _obj(experimental.get("vcp_breakout"))
    flow_persistence = _obj(experimental.get("flow_persistence"))
    rs_excess = _obj(_obj(experimental.get("relative_strength")).get("excess_return_pct"))
    experimental_text = (
        f"فیلترهای آزمایشی (بدون اثر بر امتیاز/خرید): کارایی روند ER20={_fmt(experimental.get('efficiency_ratio_20'),2)} "
        f"({experimental.get('efficiency_interpretation','نامشخص')})؛ چاپینس CHOP14={_fmt(experimental.get('choppiness_index_14'),1)} "
        f"({experimental.get('choppiness_interpretation','نامشخص')})؛ "
        f"VCP روزانه={vcp.get('label','نامشخص')}؛ جریان پول چندجلسه‌ای={flow_persistence.get('status','ناموجود')}؛ "
        f"قدرت نسبی مازاد بازده ۲۰/۶۰/۱۲۰جلسه‌ای={json.dumps(rs_excess, ensure_ascii=False)}؛ "
        f"مطالعه رویدادی walk-forward={_obj(experimental.get('walk_forward_event_study')).get('events','ناموجود')} رخداد. "
        "این نتایج اکتشافی و درون‌نمونه‌ای‌اند و تا اعتبارسنجی خارج‌ازنمونه مبنای سیگنال خرید نیستند."
    )
    trade_text = (
        horizon_plan_text + structural_context
        + "؛ مدیریت ریسک: اندازه موقعیت با ریسک یک‌درصدی سرمایه "
        "و تقسیم خروج ۴۰/۳۰/۳۰ محاسبه شود؛ این فرمول سیگنال ورود ایجاد نمی‌کند"
    )
    return (
        f"**{symbol}** با قیمت پایانی {_fmt(candidate.get('close'),0)}، امتیاز تکنیکال **{_fmt(candidate.get('score'))}/۱۰۰** "
        f"(رتبه {candidate.get('rank','—')}) و امتیاز کیفیت سیگنال **{_fmt(quality_score)} از ۱۰۰** "
        f"با برچسب {candidate.get('signal_quality_label','نامشخص')} ارزیابی شده است. "
        f"منطق کیفیت سیگنال: {quality_parts}. این امتیاز یک شاخص ابتکاریِ قدرت، پوشش داده و هم‌گرایی است و احتمال موفقیت معامله نیست. "
        f"دلایل مثبت ثبت‌شده در امتیاز تکنیکال: {reasons_text}. "
        f"خانواده‌های ضعیف‌تر: {weak_family_text}. مؤلفه‌های فاقد داده: {unavailable_text}. "
        f"تفسیر اندیکاتورهای روز آخر: {indicator_text}. ساختار پرایس‌اکشن {structure.get('trend','نامشخص')} است؛ "
        f"رویدادها: {pa_text}. الگوهای کلاسیک: {classical_text}. موج‌شماری الیوت: {wave_text}؛ وضعیت ممیزی الیوت {elliott_diag.get('status','not_reported')}. "
        f"سطوح فیبوناچی اصلاحی: {fib_text}. اجزای امتیاز تکنیکال (روند/مومنتوم/مشارکت/قدرت روند): {family_text}. " +
        f"امتیاز ترکیبی {_fmt(candidate.get('composite_score'))} با پوشش {_fmt(candidate.get('composite_coverage_pct'))}٪. " +
        f"امتیاز افق‌های معاملاتی: {trade_horizon_text}. {mtf_text}. "
        f"{experimental_text}. "
        f"پنجره‌های بررسی نمودار/بازه تاریخی (نه افق سرمایه‌گذاری): {lookback_text}. "
        f"وضعیت تعدیل تاریخچه: {adjustment_status}. "
        f"{trade_text}. سناریوی صعودی: تثبیت بالای ماشه و پولبک موفق تا هدف‌ها؛ سناریوی پایه: انتظار برای ورود در محدوده بازآزمایی و عدم تعقیب قیمت؛ سناریوی نزولی: شکست حد ابطال و خروج. " +
        f"{fundamentals_text}. وضعیت جریان پول: {flow.get('status','در دسترس نیست')}. "
        f"سلامت داده: {volume_audit_text}. " +
        f"تطبیق ردیف‌های معتبر، ابطالی، نامعلوم و تکراری فقط برای ۵۰ نماد برتر اولیه انجام شده است؛ سایر نمادها تا زمان ممیزی حجم واجد شرایط فهرست ورود نیستند. معاملات بلوکی جداگانه ارزیابی نشده‌اند. تحلیل بنیادی/کدال نیز تا دریافت صورت‌های مالی قابل مقایسه غیرفعال است. سطوح معاملاتی مشروط‌اند و پیش از سفارش باید نقدشوندگی و وضعیت جاری نماد دوباره بررسی شود."
    )




def _render_mobile_investor_html(candidates: list[dict], trade_rows: list[dict],
                                 charts: list[dict], output_path: str | Path) -> str:
    """Render a mobile-first Persian card report with both trading horizons."""
    import html
    from datetime import datetime, timezone

    def esc(value):
        return html.escape(str(value if value is not None else "—"))

    def number(value, digits=0):
        try:
            value = float(value)
            return f"{value:,.{digits}f}" if math.isfinite(value) else "—"
        except (TypeError, ValueError):
            return "—"

    def finite(value):
        try:
            value = float(value)
            return value if math.isfinite(value) else None
        except (TypeError, ValueError):
            return None

    labels = {
        "blocked_pending_data_validation": "مسدود؛ کنترل داده",
        "not_a_buy_now_wait_for_setup": "فعلاً فرصت خرید تأییدشده نیست",
        "wait_for_entry_confirmation": "در انتظار تأیید ورود",
        "wait_for_deeper_pullback": "انتظار اصلاح عمیق‌تر",
        "wait_for_close_above_breakout_trigger": "انتظار تثبیت بالای ماشه شکست",
        "wait_for_breakout_retest": "انتظار بازآزمایی شکست",
        "unavailable_no_medium_term_plan": "برنامه میان‌مدت در دسترس نیست",
        "verified": "تأییدشده",
        "unverified": "تأییدنشده",
        "not_audited_volume_rule_excluded": "حجم ممیزی نشده؛ خارج از قاعده",
    }
    by_symbol = {str(x.get("symbol", "")): x for x in trade_rows}
    chart_by_symbol = {str(x.get("symbol", "")): x for x in charts}
    buy_count = sum(bool(x.get("buy_now")) for x in trade_rows)
    wait_count = sum(x.get("overall_entry_decision") == "wait_for_entry_confirmation" for x in trade_rows)
    setup_count = sum(x.get("overall_entry_decision") == "not_a_buy_now_wait_for_setup" for x in trade_rows)
    blocked_count = sum(x.get("overall_entry_decision") == "blocked_pending_data_validation" for x in trade_rows)

    def plan_card(plan, title, support_key, resistance_key, decision):
        if not isinstance(plan, dict) or not plan:
            return f'<section class="horizon unavailable"><h4>{title}</h4><p>برای این افق برنامه مستقل و معتبر تولید نشده است.</p></section>'
        pullback = plan.get("pullback_entry_status") == "available"
        pb = (f'<p><b>محدوده پولبک:</b> {number(plan.get("pullback_entry_low"))} تا {number(plan.get("pullback_entry_high"))}'
              f' | <b>حد ضرر:</b> {number(plan.get("pullback_stop_loss"))}'
              f' | <b>اهداف:</b> {number(plan.get("pullback_target_1"))} / {number(plan.get("pullback_target_2"))} / {number(plan.get("pullback_target_3"))}</p>'
              if pullback else '<p><b>پولبک:</b> در این مقطع محدوده معتبر ندارد؛ ورود پولبکی صادر نشده است.</p>')
        breakout_status = plan.get("breakout_status", "unavailable")
        return f'''<section class="horizon">
          <h4>{title} — مبنای سطوح: {esc(plan.get("lookback_sessions", "—"))} جلسه؛ ATR{esc(plan.get("atr_period", "—"))}: {number(plan.get("atr_value"))}</h4><p class="decision">{esc(labels.get(decision, decision or "نامشخص"))}</p>
          {pb}
          <p><b>شکست:</b> ماشه {number(plan.get("breakout_trigger"))}؛ بازآزمایی {number(plan.get("breakout_retest_zone_low"))} تا {number(plan.get("breakout_retest_zone_high"))}؛ وضعیت {esc(breakout_status)}</p>
          <p><b>حد ضرر شکست:</b> {number(plan.get("breakout_stop_loss"))}
          | <b>اهداف:</b> {number(plan.get("breakout_target_1"))} / {number(plan.get("breakout_target_2"))} / {number(plan.get("breakout_target_3"))}</p>
          <p><b>حمایت/مقاومت:</b> {number(plan.get(support_key))} / {number(plan.get(resistance_key))}</p>
        </section>'''

    cards = []
    for pos, candidate in enumerate(candidates, 1):
        symbol = str(candidate.get("symbol", ""))
        row = by_symbol.get(symbol, {})
        plans = _obj(candidate.get("trade_plan_by_horizon"))
        chart = chart_by_symbol.get(symbol)
        chart_html = (f'<figure><img src="{esc(chart.get("path"))}" alt="نمودار تکنیکال {esc(symbol)}"><figcaption>نمودار چندبازه‌ای و سطوح سناریویی؛ مسیرهای برآوردی پیش‌بینی قطعی نیستند.</figcaption></figure>'
                      if chart and chart.get("path") else '<p class="muted">نمودار این نماد در این اجرا تولید نشده است.</p>')
        status = row.get("overall_entry_decision", "unavailable")
        snapshot = _obj(candidate.get("indicator_snapshot"))
        rsi = finite(snapshot.get("RSI_14"))
        mfi = finite(snapshot.get("MFI_14"))
        warnings = []
        if rsi is not None and rsi >= 70:
            warnings.append(f"RSI بالا و احتمال کشیدگی قیمت ({number(rsi,1)})")
        if mfi is not None and mfi >= 80:
            warnings.append(f"MFI بالا؛ ریسک ورود پس از جهش ({number(mfi,1)})")
        short_plan = plans.get("short_term_1_2w") if isinstance(plans, dict) else None
        medium_plan = plans.get("medium_term_3_6m") if isinstance(plans, dict) else None
        comparable = ("breakout_trigger", "breakout_stop_loss", "breakout_target_1",
                      "breakout_target_2", "breakout_target_3")
        same_levels = (isinstance(short_plan, dict) and isinstance(medium_plan, dict)
                       and all(short_plan.get(k) == medium_plan.get(k) for k in comparable))
        if same_levels:
            warnings.append("سطوح شکست/حدضرر/اهداف دو افق در این اسکن یکسان محاسبه شده‌اند؛ این همسانی را به‌عنوان تأیید مستقل دو افق تفسیر نکنید.")
        warning_html = (f'<p class="warning"><b>هشدارهای تحلیلی:</b> {esc("؛ ".join(warnings))}</p>'
                        if warnings else '<p class="muted">هشدار شاخصیِ ویژه ثبت نشده است؛ این به معنی نبود ریسک نیست.</p>')
        cards.append(f'''<article class="stock">
          <header><div><small>رتبه {esc(candidate.get("rank") or pos)}</small><h2>{esc(symbol)}</h2></div>
          <span class="pill">{esc(labels.get(status, status))}</span></header>
          <div class="metrics">
            <div><small>قیمت پایانی</small><b>{number(candidate.get("close"))}</b></div>
            <div><small>امتیاز تکنیکال</small><b>{number(candidate.get("score"),1)} / 100</b></div>
            <div><small>کیفیت سیگنال · {esc({"high_heuristic": "بالا*", "moderate_heuristic": "متوسط*", "low_heuristic": "پایین*"}.get(candidate.get("signal_quality_label"), "ناموجود"))}</small><b>{number(candidate.get("signal_quality_score"),1)} / 100</b></div>
          </div>
          <p><b>دلایل تکنیکال:</b> {esc("؛ ".join(candidate.get("reasons", [])[:5]) or "دلیل مثبت ثبت نشده")}</p>
          <p><b>خانواده‌های امتیاز:</b> {esc("؛ ".join(f"{k}: {number((v or {}).get('score'),1)}" for k,v in _obj(candidate.get("family_scores")).items()) or "داده موجود نیست")}</p>
          {warning_html}
          {plan_card(plans.get("short_term_1_2w"), "برنامه کوتاه‌مدت (۱ تا ۲ هفته)", "support_20", "resistance_20", row.get("overall_entry_decision"))}
          {plan_card(plans.get("medium_term_3_6m"), "برنامه میان‌مدت (۳ تا ۶ ماه)", "support_120", "resistance_120", row.get("medium_term_overall_decision"))}
          <p class="audit"><b>ممیزی حجم:</b> {esc(labels.get(row.get("volume_audit_status"), row.get("volume_audit_status", "نامشخص")))}
          | ردیف ابطالی: {esc(row.get("canceled_rows", "—"))} | وضعیت نامعلوم: {esc(row.get("unknown_status_rows", "—"))}</p>
          {chart_html}
        </article>''')

    html_doc = f'''<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>گزارش تحلیلی نمادهای منتخب بورس تهران</title><style>
    @page {{size:A4;margin:12mm}} * {{box-sizing:border-box}}
    body {{font-family:"Noto Naskh Arabic","DejaVu Sans",sans-serif;color:#203040;background:#f5f7fa;margin:0;line-height:1.9}}
    main {{max-width:980px;margin:auto;padding:18px}}
    h1 {{font-size:23px;margin:0}} .intro {{background:#edf3f7;padding:14px 18px;border-radius:12px;margin:16px 0}}
    .summary {{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:14px 0 22px}}
    .summary div,.metrics div {{background:#f1f4f8;border-radius:9px;padding:10px;text-align:center}}
    .summary b,.metrics b {{display:block;font-size:19px}} small {{color:#637386}}
    .stock {{background:white;border:1px solid #dce3e9;border-radius:14px;padding:16px;margin:0 0 18px;break-inside:auto;page-break-inside:auto}}
    .warning {{background:#fff3e8;border-right:4px solid #d97706;padding:8px 11px;border-radius:7px;color:#75420c}}
    header {{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #e6ebef;padding-bottom:8px;gap:8px}}
    h2 {{margin:0;color:#155477;font-size:21px}} header small {{display:block}}
    .pill {{background:#fff3dd;color:#79541c;padding:5px 10px;border-radius:8px;font-size:12px}}
    .metrics {{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:12px 0}}
    .horizon {{background:#f8fafc;border:1px solid #e1e7ed;border-radius:10px;padding:10px 13px;margin:10px 0}}
    .horizon h4 {{margin:0;color:#244b62;font-size:15px}} .decision {{font-weight:bold;color:#815b1e}}
    .unavailable {{background:#fff8ee}} .audit {{background:#eef6f1;padding:8px;border-radius:8px}}
    figure {{margin:12px 0 0;break-inside:avoid;page-break-inside:avoid}} img {{width:100%;height:auto;max-height:155mm;object-fit:contain;display:block}} figcaption,.muted {{font-size:12px;color:#687887}}
    .foot {{font-size:12px;color:#596a78;margin:18px 0}}
    @media(max-width:600px) {{main{{padding:10px}} .summary{{grid-template-columns:repeat(2,minmax(0,1fr))}} .stock{{padding:12px}} h1{{font-size:19px}}}}
    </style></head><body><main>
    <h1>گزارش تصمیم معاملاتی نمادهای منتخب بورس تهران</h1>
    <div class="intro">خلاصه ۲۰ نماد برتر بر اساس آخرین اسکن. امتیاز تکنیکال و کیفیت سیگنال شاخص‌های تشخیصی هستند و احتمال سود نیستند. هیچ رتبه‌ای به‌تنهایی مجوز خرید نیست. سطوح هر افق با تعداد جلسات مبنای خودش نمایش داده می‌شود؛ اگر سطوح دو افق برابر باشند، گزارش آن را صریحاً هشدار می‌دهد.</div>
    <div class="summary">
      <div>خرید فوری<b>{buy_count}</b></div><div>انتظار تأیید ورود<b>{wait_count}</b></div>
      <div>انتظار شکل‌گیری موقعیت<b>{setup_count}</b></div><div>مسدود؛ کنترل داده<b>{blocked_count}</b></div>
    </div>
    {''.join(cards)}
    <div class="foot">روش استفاده: ورود فقط پس از تحقق شرط سناریو، تأیید قیمت پایانی/رفتار قیمت، کنترل مجدد قیمت زنده و نقدشوندگی مجاز است. داده‌های حجم شامل ابطالی‌ها و وضعیت‌های نامعلوم‌اند؛ موارد تأییدنشده نباید مبنای ورود باشند. سطوح و سناریوها تضمین تحقق قیمت نیستند. تاریخ ساخت: {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}.</div>
    </main></body></html>'''
    target = Path(output_path)
    target.write_text(html_doc, encoding="utf-8")
    return str(target)


def generate_investor_pack(scored: pd.DataFrame, history_cache: dict, report_dir: str | Path) -> dict:
    """Write an investor-facing Markdown, JSON, CSV and one clear chart per top candidate."""
    root = Path(report_dir)
    root.mkdir(parents=True, exist_ok=True)
    if isinstance(scored, pd.DataFrame):
        candidates = scored.head(20).to_dict("records")
    elif isinstance(scored, (list, tuple)):
        # Preserve the exact upstream candidate ranking (e.g. composite top-20).
        candidates = [dict(item) for item in scored[:20] if isinstance(item, dict)]
    else:
        candidates = []
    lookback_rows, trade_horizon_rows, mtf_rows, trade_rows, paragraphs, charts, errors, indicator_rows, chart_missing = [], [], [], [], [], [], [], [], []
    for position, candidate in enumerate(candidates, start=1):
        candidate = dict(candidate)
        raw_plans = _obj(candidate.get("trade_plan_by_horizon"))
        candidate["trade_plan_by_horizon"] = {
            key: _safe_horizon_plan(value)
            for key, value in raw_plans.items()
        }
        current_rank = candidate.get("rank")
        if current_rank is None or pd.isna(current_rank):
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
        horizon_plans = _obj(candidate.get("trade_plan_by_horizon"))
        short_plan = horizon_plans.get("short_term_1_2w")
        medium_plan = horizon_plans.get("medium_term_3_6m")
        short_plan = short_plan if isinstance(short_plan, dict) else {}
        medium_plan = medium_plan if isinstance(medium_plan, dict) else {}
        volume_audit = _obj(candidate.get("volume_audit"))
        # Decisions are attached to each canonical horizon plan by scanner.py.
        # Read them from those plans (the presentation candidates are separate objects).
        short_decision = _obj(short_plan.get("entry_decision"))
        medium_decision = _obj(medium_plan.get("entry_decision"))
        trade_decision = short_decision
        pullback_available = short_plan.get("pullback_entry_status") == "available"
        trade_rows.append({
            "rank": candidate.get("rank"), "symbol": symbol, "close": candidate.get("close"),
            "technical_score": candidate.get("score"), "signal_quality_score": candidate.get("signal_quality_score"),
            "signal_quality_label": candidate.get("signal_quality_label", "unavailable"),
            "entry_low": short_plan.get("breakout_retest_zone_low"), "entry_high": short_plan.get("breakout_retest_zone_high"),
            "breakout_trigger": short_plan.get("breakout_trigger"), "stop_loss": short_plan.get("breakout_stop_loss"),
            "target1_low": short_plan.get("breakout_target_1_zone_low"), "target1_high": short_plan.get("breakout_target_1_zone_high"),
            "target2_low": short_plan.get("breakout_target_2_zone_low"), "target2_high": short_plan.get("breakout_target_2_zone_high"),
            "target3": short_plan.get("breakout_target_3"),
            "rr_target1": short_plan.get("breakout_reward_risk_target_1"), "rr_target2": short_plan.get("breakout_reward_risk_target_2"),
            "rr_target3": short_plan.get("breakout_reward_risk_target_3"),
            "pullback_entry_low": short_plan.get("pullback_entry_low") if pullback_available else None,
            "pullback_entry_high": short_plan.get("pullback_entry_high") if pullback_available else None,
            "pullback_stop_loss": short_plan.get("pullback_stop_loss") if pullback_available else None,
            "pullback_target1": short_plan.get("pullback_target_1") if pullback_available else None,
            "pullback_target2": short_plan.get("pullback_target_2") if pullback_available else None,
            "pullback_target3": short_plan.get("pullback_target_3") if pullback_available else None,
            "pullback_entry_status": short_plan.get("pullback_entry_status", "unavailable"),
            "breakout_status": short_plan.get("breakout_status", "unavailable"),
            "medium_breakout_status": medium_plan.get("breakout_status", "unavailable"),
            "pullback_rr_target3": short_plan.get("pullback_reward_risk_target_3") if pullback_available else None,
            "short_term_plan": json.dumps(short_plan, ensure_ascii=False) if short_plan else None,
            "medium_term_plan": json.dumps(medium_plan, ensure_ascii=False) if medium_plan else None,
            "canceled_rows": volume_audit.get("canceled_rows"),
            "unknown_status_rows": volume_audit.get("unknown_status_rows"),
            "ntran_collision_groups": volume_audit.get("ntran_collision_groups"),
            "volume_difference": volume_audit.get("difference"),
            "valid_volume_matches_daily": volume_audit.get("valid_volume_matches_daily"),
            "volume_complete": volume_audit.get("volume_complete"),
            "valid_volume": volume_audit.get("valid_volume"),
            "daily_volume": volume_audit.get("daily_volume"),
            "support20": short_plan.get("support_20"), "resistance20": short_plan.get("resistance_20"),
            "support120": medium_plan.get("support_120"), "resistance120": medium_plan.get("resistance_120"),
            "atr14": short_plan.get("atr_14"), "entry_status": short_plan.get("pullback_entry_status"),
            "risk_budget_formula": "capital * 0.01 / (entry_price - stop_loss)",
            "volume_audit_status": candidate.get("volume_audit_status"),
            "overall_entry_decision": trade_decision.get("overall_status"),
            "buy_now": bool(trade_decision.get("buy_now", False)),
            "short_term_pullback_decision": _obj(short_decision.get("pullback")).get("status"),
            "short_term_breakout_decision": _obj(short_decision.get("breakout")).get("status"),
            "medium_term_overall_decision": medium_decision.get("overall_status") or "unavailable_no_medium_term_plan",
            "short_term_decision_reasons": json.dumps(short_decision.get("data_gates", {}), ensure_ascii=False),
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
            "Canceled/unknown/duplicate trade-row reconciliation is performed for the expanded top-50 shortlist; block-trade assessment remains separate and is not inferred from regular trades.",
            "Risk/reward references are conditional and not executable orders until entry confirmation.",
            "Walk-forward backtesting is not executed in this scan; the research module exists but has not yet been integrated into the investor report.",
        ],
    }
    (root / "investor_report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    mobile_html_file = _render_mobile_investor_html(candidates, trade_rows, charts, root / "investor_mobile_report.html")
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
        "mobile_html_file": mobile_html_file,
        "chart_package_type": "investor_top20_ohlc_dashboards",
        "chart_directory": str(root / "investor_charts"),
        "charts_generated": len(charts),
        "charts_validated": sum(1 for item in charts if item.get("file_validation", {}).get("valid")),
        "charts_expected": len(candidates),
        "charts_missing": len(chart_missing),
        "charts_failed": len(errors),
        "chart_errors": errors,
    }
