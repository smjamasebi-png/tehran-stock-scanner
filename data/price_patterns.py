"""Heuristic Elliott-wave and classical-pattern screening.

These are candidate detectors, not a substitute for chart review. All pivots
use confirmed local extrema; outputs include a status and confidence so that
an unconfirmed pattern is never presented as a completed signal.
"""
from __future__ import annotations

import math
import pandas as pd


def _finite_float(value) -> float | None:
    """Convert one scalar without invoking pandas' array missing-value path."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _last_close(history: pd.DataFrame) -> float | None:
    if history is None or history.empty or "close" not in history.columns:
        return None
    return _finite_float(history["close"].iloc[-1])


def _pivots(history: pd.DataFrame, window: int = 3) -> list[dict]:
    # Convert each cell once to a Python scalar. The previous implementation
    # repeatedly called pandas Series.max/min on overlapping slices for every
    # bar; those operations repeatedly entered pandas' native missing-value
    # machinery in the per-symbol hot path.
    highs = [_finite_float(value) for value in history["high"].tolist()]
    lows = [_finite_float(value) for value in history["low"].tolist()]
    found = []
    for i in range(window, len(highs) - window):
        h, lo = highs[i], lows[i]
        if h is None or lo is None:
            continue
        high_window = [value for value in highs[i-window:i+window+1] if value is not None]
        low_window = [value for value in lows[i-window:i+window+1] if value is not None]
        if not high_window or not low_window:
            continue
        is_high = h >= max(high_window)
        is_low = lo <= min(low_window)
        if is_high and is_low:
            continue
        if is_high:
            found.append({"index": i, "kind": "H", "price": float(h)})
        elif is_low:
            found.append({"index": i, "kind": "L", "price": float(lo)})
    # Consecutive pivots of the same kind collapse to the more extreme one.
    result = []
    for pivot in found:
        if result and result[-1]["kind"] == pivot["kind"]:
            better = (pivot["price"] > result[-1]["price"] if pivot["kind"] == "H"
                      else pivot["price"] < result[-1]["price"])
            if better:
                result[-1] = pivot
        else:
            result.append(pivot)
    return result


def _line_slope(points: list[dict]) -> float:
    if len(points) < 2:
        return 0.0
    # Scalar least-squares regression avoids an unnecessary native LAPACK call.
    x = [float(p["index"]) for p in points]
    y = [float(p["price"]) for p in points]
    x_mean = sum(x) / len(x)
    y_mean = sum(y) / len(y)
    denominator = sum((value - x_mean) ** 2 for value in x)
    if denominator <= 0:
        return 0.0
    numerator = sum(
        (x_value - x_mean) * (y_value - y_mean)
        for x_value, y_value in zip(x, y)
    )
    return numerator / denominator


def _pattern(name: str, direction: str, status: str, confidence: float,
             pivots: list[dict], trigger: float | None = None,
             invalidation: float | None = None, note: str = "") -> dict:
    return {
        "name": name, "direction": direction, "status": status,
        "confidence": round(max(0.0, min(1.0, confidence)), 2),
        "trigger": round(trigger, 4) if trigger is not None else None,
        "invalidation": round(invalidation, 4) if invalidation is not None else None,
        "pivot_indices": [p["index"] for p in pivots],
        "note": note,
    }


def detect_elliott_candidates(history: pd.DataFrame, pivots: list[dict]) -> list[dict]:
    """Search recent confirmed swing windows for rule-valid five-wave impulse candidates.

    This is deliberately conservative: no count is forced when the Elliott
    overlap/retracement/third-wave rules are not satisfied.
    """
    found = []
    close = _last_close(history)
    if close is None or len(pivots) < 4:
        return found

    # Inspect several recent six-pivot windows rather than only the final six.
    # This avoids missing a recently completed impulse because one extra pivot
    # has already formed, while the 90-bar recency gate prevents stale counts.
    recent = pivots[-36:]
    last_bar = len(history) - 1
    impulse_start = max(0, len(recent) - 18)
    impulse_end = max(impulse_start, len(recent) - 5)
    for offset in range(impulse_start, impulse_end):
        p = recent[offset:offset + 6]
        if len(p) != 6 or last_bar - int(p[-1]["index"]) > 90:
            continue
        prices = [float(x["price"]) for x in p]
        kinds = "".join(x["kind"] for x in p)
        if kinds == "LHLHLH":
            l0, h1, l2, h3, l4, h5 = prices
            w1, w3, w5 = h1-l0, h3-l2, h5-l4
            # Wave 2 may not retrace 100% of wave 1; wave 3 is not the shortest;
            # wave 4 must not overlap wave 1 territory.
            valid = (
                w1 > 0 and w3 > 0 and w5 > 0
                and l2 > l0 and h3 > h1 and l4 > h1 and h5 > h3
                and w3 >= min(w1, w5)
            )
            if valid:
                retrace2 = (h1-l2)/w1
                confidence = 0.62 + (0.08 if retrace2 < 0.618 else 0.0)
                status = "confirmed_candidate" if close >= h5 else (
                    "completed_unconfirmed" if close >= l4 else "invalidated"
                )
                found.append(_pattern(
                    "bullish_elliott_impulse_1_to_5", "bullish", status,
                    confidence, p, trigger=h5, invalidation=l4,
                    note=f"Recent 5-wave impulse candidate; wave2 retracement={retrace2:.2%}; wave4 does not overlap wave1. Heuristic count, manual review required."
                ))
        elif kinds == "HLHLHL":
            h0, l1, h2, l3, h4, l5 = prices
            w1, w3, w5 = h0-l1, h2-l3, h4-l5
            valid = (
                w1 > 0 and w3 > 0 and w5 > 0
                and h2 < h0 and l3 < l1 and h4 < l1 and l5 < l3
                and w3 >= min(w1, w5)
            )
            if valid:
                retrace2 = (h0-l1 and (h2-l1)/(h0-l1)) if h0 != l1 else 0.0
                confidence = 0.62 + (0.08 if 0 < retrace2 < 0.618 else 0.0)
                status = "confirmed_candidate" if close <= l5 else (
                    "completed_unconfirmed" if close <= h4 else "invalidated"
                )
                found.append(_pattern(
                    "bearish_elliott_impulse_1_to_5", "bearish", status,
                    confidence, p, trigger=l5, invalidation=h4,
                    note=f"Recent 5-wave impulse candidate; wave2 retracement={retrace2:.2%}; wave4 does not overlap wave1. Heuristic count, manual review required."
                ))
    # Conservative three-leg ABC correction candidates. A bullish correction
    # is only considered complete after price reclaims the B pivot; bearish
    # completion requires a close below the B pivot.
    if len(pivots) >= 5:
        p = pivots[-4:]
        prices = [float(x["price"]) for x in p]
        kinds = "".join(x["kind"] for x in p)
        if kinds == "HLHL" and last_bar - int(p[-1]["index"]) <= 60:
            a0, a1, b1, c1 = prices
            a_len = a0 - a1
            b_retrace = (b1 - a1) / a_len if a_len > 0 else 0
            c_extension = (b1 - c1) / a_len if a_len > 0 else 0
            prior_low = float(pivots[-5]["price"])
            if a_len > 0 and 0.382 <= b_retrace <= 0.886 and 0.618 <= c_extension <= 1.618 and c1 > prior_low:
                found.append(_pattern(
                    "bullish_elliott_abc_correction", "bullish",
                    "confirmed_candidate" if close > b1 else "forming",
                    0.60, p, trigger=b1, invalidation=c1,
                    note=f"Heuristic A-B-C correction; B retracement={b_retrace:.2%}, C/A={c_extension:.2f}; close above B pivot required."
                ))
        elif kinds == "LHLH" and last_bar - int(p[-1]["index"]) <= 60:
            a0, a1, b1, c1 = prices
            a_len = a1 - a0
            b_retrace = (a1 - b1) / a_len if a_len > 0 else 0
            c_extension = (c1 - b1) / a_len if a_len > 0 else 0
            prior_high = float(pivots[-5]["price"])
            if a_len > 0 and 0.382 <= b_retrace <= 0.886 and 0.618 <= c_extension <= 1.618 and c1 < prior_high:
                found.append(_pattern(
                    "bearish_elliott_abc_correction", "bearish",
                    "confirmed_candidate" if close < b1 else "forming",
                    0.60, p, trigger=b1, invalidation=c1,
                    note=f"Heuristic A-B-C correction; B retracement={b_retrace:.2%}, C/A={c_extension:.2f}; close below B pivot required."
                ))

    # Keep the latest valid count for each pattern/direction combination.
    latest = {}
    for item in found:
        key = (item["name"], item["direction"])
        if key not in latest or item["pivot_indices"][-1] > latest[key]["pivot_indices"][-1]:
            latest[key] = item
    return list(latest.values())


def detect_classical_patterns(history: pd.DataFrame, pivots: list[dict]) -> list[dict]:
    found = []
    if not pivots:
        return found
    close = _last_close(history)
    if close is None:
        return found
    recent = pivots[-7:]

    # Head-and-shoulders / inverse head-and-shoulders.
    if len(recent) >= 5:
        p = recent[-5:]
        kinds = "".join(x["kind"] for x in p)
        vals = [x["price"] for x in p]
        if kinds == "HLHLH":
            left, neck1, head, neck2, right = vals
            shoulders = abs(left-right) / max(left, right, 1e-9)
            neck = (neck1+neck2)/2
            if head > max(left, right) and shoulders <= 0.08 and abs(neck1-neck2)/max(neck,1e-9) <= 0.08:
                found.append(_pattern(
                    "head_and_shoulders", "bearish",
                    "invalidated" if close > head else ("confirmed" if close < neck else "forming"),
                    0.72 if close < neck else 0.60, p, trigger=neck,
                    invalidation=head, note="Neckline break confirms the bearish pattern."
                ))
        elif kinds == "LHLHL":
            left, neck1, head, neck2, right = vals
            shoulders = abs(left-right) / max(left, right, 1e-9)
            neck = (neck1+neck2)/2
            if head < min(left, right) and shoulders <= 0.08 and abs(neck1-neck2)/max(neck,1e-9) <= 0.08:
                found.append(_pattern(
                    "inverse_head_and_shoulders", "bullish",
                    "invalidated" if close < head else ("confirmed" if close > neck else "forming"),
                    0.72 if close > neck else 0.60, p, trigger=neck,
                    invalidation=head, note="Neckline break confirms the bullish pattern."
                ))

    # Double top / bottom from the latest same-side pivots and intervening pivot.
    if len(recent) >= 3:
        p = recent[-3:]
        a, mid, b = p
        if a["kind"] == b["kind"] == "H" and mid["kind"] == "L":
            similarity = abs(a["price"]-b["price"]) / max(a["price"], b["price"], 1e-9)
            if similarity <= 0.035:
                found.append(_pattern(
                    "double_top", "bearish",
                    "invalidated" if close > max(a["price"],b["price"]) else ("confirmed" if close < mid["price"] else "forming"),
                    0.75 if close < mid["price"] else 0.58, p,
                    trigger=mid["price"], invalidation=max(a["price"],b["price"]),
                    note="A close below the intervening trough confirms the pattern."
                ))
        if a["kind"] == b["kind"] == "L" and mid["kind"] == "H":
            similarity = abs(a["price"]-b["price"]) / max(a["price"], b["price"], 1e-9)
            if similarity <= 0.035:
                found.append(_pattern(
                    "double_bottom", "bullish",
                    "invalidated" if close < min(a["price"],b["price"]) else ("confirmed" if close > mid["price"] else "forming"),
                    0.75 if close > mid["price"] else 0.58, p,
                    trigger=mid["price"], invalidation=min(a["price"],b["price"]),
                    note="A close above the intervening peak confirms the pattern."
                ))

    # Triangles and wedges: regression on at least three recent highs/lows.
    highs = [x for x in recent if x["kind"] == "H"][-3:]
    lows = [x for x in recent if x["kind"] == "L"][-3:]
    if len(highs) == 3 and len(lows) == 3:
        hs, ls = _line_slope(highs), _line_slope(lows)
        scale = max(abs(close), 1e-9)
        hspan = (max(x["price"] for x in highs)-min(x["price"] for x in highs))/scale
        lspan = (max(x["price"] for x in lows)-min(x["price"] for x in lows))/scale
        p = sorted(highs+lows, key=lambda x:x["index"])
        upper_now = highs[-1]["price"] + hs * (len(history)-1-highs[-1]["index"])
        lower_now = lows[-1]["price"] + ls * (len(history)-1-lows[-1]["index"])
        if hs < 0 < ls and hspan > 0.005 and lspan > 0.005:
            name, direction = "symmetrical_triangle", "neutral"
        elif abs(hs) <= scale*0.00015 and ls > 0 and lspan > 0.005:
            name, direction = "ascending_triangle", "bullish"
        elif abs(ls) <= scale*0.00015 and hs < 0 and hspan > 0.005:
            name, direction = "descending_triangle", "bearish"
        elif hs < 0 and ls < 0 and abs(hs) > abs(ls):
            name, direction = "falling_wedge", "bullish"
        elif hs > 0 and ls > 0 and abs(ls) > abs(hs):
            name, direction = "rising_wedge", "bearish"
        else:
            name = direction = None
        if name:
            if direction == "bullish":
                status = "confirmed" if close > upper_now else ("invalidated" if close < lower_now else "forming")
            elif direction == "bearish":
                status = "confirmed" if close < lower_now else ("invalidated" if close > upper_now else "forming")
            else:
                status = "confirmed" if (close > upper_now or close < lower_now) else "forming"
            found.append(_pattern(
                name, direction, status, 0.60 if status == "forming" else 0.72,
                p, trigger=upper_now if direction != "bearish" else lower_now,
                invalidation=lower_now if direction != "bearish" else upper_now,
                note="Trendlines are regression estimates through confirmed swing pivots."
            ))
    return found


def analyze_price_patterns(history: pd.DataFrame, window: int = 3) -> dict:
    """Return candidate Elliott and classical structures from validated OHLC data."""
    if history is None or history.empty or len(history) < 40:
        return {"status": "insufficient_history", "pivot_count": 0,
                "elliott": [], "classical": []}
    required = {"high", "low", "close"}
    if not required.issubset(history.columns):
        return {"status": "missing_ohlc", "pivot_count": 0,
                "elliott": [], "classical": []}
    pivots = _pivots(history, window=window)
    elliott = detect_elliott_candidates(history, pivots)
    return {
        "status": "analyzed" if len(pivots) >= 6 else "insufficient_pivots",
        "pivot_count": len(pivots),
        "elliott": elliott,
        "elliott_diagnostics": {
            "status": "candidate_found" if elliott else "no_valid_recent_impulse_count",
            "recent_pivots_examined": min(len(pivots), 36),
            "recency_gate_bars": 90,
            "note": "No Elliott count is forced; corrective A-B-C labels remain heuristic and require manual chart review.",
        },
        "classical": detect_classical_patterns(history, pivots),
        "method": "confirmed_local_extrema_heuristic",
    }
