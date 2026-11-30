"""Rule-based price-action analysis on validated daily OHLCV bars.

Breaks are confirmed by a close beyond a confirmed swing level. A wick-only
pierce is reported as a sweep/rejection, not as a confirmed structural break.
"""
from __future__ import annotations

import math
import pandas as pd

from data.price_patterns import _pivots


def _num(row, key):
    value = pd.to_numeric(pd.Series([row.get(key)]), errors="coerce").iloc[0]
    return float(value) if pd.notna(value) else float("nan")


def _candle_read(history: pd.DataFrame) -> list[dict]:
    if len(history) < 2:
        return []
    row, prev = history.iloc[-1], history.iloc[-2]
    o, h, l, c = (_num(row, k) for k in ("open", "high", "low", "close"))
    po, pc = (_num(prev, k) for k in ("open", "close"))
    if not all(math.isfinite(x) for x in (o,h,l,c,po,pc)) or h <= l:
        return []
    body = abs(c-o)
    span = h-l
    upper = h-max(o,c)
    lower = min(o,c)-l
    signals = []
    bullish_engulf = c > o and pc < po and o <= pc and c >= po
    bearish_engulf = c < o and pc > po and o >= pc and c <= po
    if bullish_engulf:
        signals.append({"name":"bullish_engulfing","direction":"bullish","status":"confirmed","confidence":0.68})
    if bearish_engulf:
        signals.append({"name":"bearish_engulfing","direction":"bearish","status":"confirmed","confidence":0.68})
    if body/span <= 0.30 and lower >= 2*max(body, span*0.02) and upper <= span*0.25:
        signals.append({"name":"hammer_or_bullish_pin_bar","direction":"bullish","status":"confirmed","confidence":0.58})
    if body/span <= 0.30 and upper >= 2*max(body, span*0.02) and lower <= span*0.25:
        signals.append({"name":"shooting_star_or_bearish_pin_bar","direction":"bearish","status":"confirmed","confidence":0.58})
    if body/span <= 0.10:
        signals.append({"name":"doji","direction":"neutral","status":"confirmed","confidence":0.45})
    ph, pl = _num(prev,"high"), _num(prev,"low")
    if math.isfinite(ph) and math.isfinite(pl) and h < ph and l > pl:
        signals.append({"name":"inside_bar","direction":"neutral","status":"forming","confidence":0.50})
    return signals


def _market_structure(history: pd.DataFrame, pivots: list[dict]) -> dict:
    highs = [p for p in pivots if p["kind"] == "H"]
    lows = [p for p in pivots if p["kind"] == "L"]
    close = _num(history.iloc[-1], "close")
    if len(highs) < 2 or len(lows) < 2:
        return {"trend":"unclear","events":[],"last_swing_high":None,"last_swing_low":None}
    hh = highs[-1]["price"] > highs[-2]["price"]
    hl = lows[-1]["price"] > lows[-2]["price"]
    lh = highs[-1]["price"] < highs[-2]["price"]
    ll = lows[-1]["price"] < lows[-2]["price"]
    trend = "bullish" if hh and hl else ("bearish" if lh and ll else "range_or_transition")
    events = []
    last_high, last_low = highs[-1], lows[-1]
    prev_high, prev_low = highs[-2], lows[-2]
    if trend == "bullish":
        if close > last_high["price"]:
            events.append({"name":"bullish_bos","status":"confirmed","level":last_high["price"]})
        elif close < last_low["price"]:
            events.append({"name":"bearish_choch","status":"confirmed","level":last_low["price"]})
    elif trend == "bearish":
        if close < last_low["price"]:
            events.append({"name":"bearish_bos","status":"confirmed","level":last_low["price"]})
        elif close > last_high["price"]:
            events.append({"name":"bullish_choch","status":"confirmed","level":last_high["price"]})
    # Wick sweep: price pierces a prior pivot but closes back across it.
    high, low = _num(history.iloc[-1],"high"), _num(history.iloc[-1],"low")
    if math.isfinite(high) and high > prev_high["price"] and close <= prev_high["price"]:
        events.append({"name":"buy_side_sweep_or_failed_breakout","status":"confirmed","level":prev_high["price"]})
    if math.isfinite(low) and low < prev_low["price"] and close >= prev_low["price"]:
        events.append({"name":"sell_side_sweep_or_failed_breakdown","status":"confirmed","level":prev_low["price"]})
    return {
        "trend":trend,"events":events,
        "last_swing_high":last_high["price"],"last_swing_low":last_low["price"],
        "higher_high":bool(hh),"higher_low":bool(hl),
        "lower_high":bool(lh),"lower_low":bool(ll),
    }


def _breakout_retest(history: pd.DataFrame, lookback: int = 20) -> list[dict]:
    if len(history) < lookback + 2:
        return []
    recent = history.tail(lookback+2).reset_index(drop=True)
    prior = recent.iloc[:-1]
    row = recent.iloc[-1]
    close, high, low = (_num(row,k) for k in ("close","high","low"))
    resistance = pd.to_numeric(prior["high"], errors="coerce").max()
    support = pd.to_numeric(prior["low"], errors="coerce").min()
    out=[]
    if close > resistance:
        out.append({"name":"range_breakout_up","direction":"bullish","status":"confirmed","trigger":float(resistance),"confidence":0.66})
    elif high > resistance and close <= resistance:
        out.append({"name":"failed_upside_breakout","direction":"bearish","status":"confirmed","trigger":float(resistance),"confidence":0.60})
    if close < support:
        out.append({"name":"range_breakdown","direction":"bearish","status":"confirmed","trigger":float(support),"confidence":0.66})
    elif low < support and close >= support:
        out.append({"name":"failed_downside_breakdown","direction":"bullish","status":"confirmed","trigger":float(support),"confidence":0.60})
    # Retest: previous bar broke out, current bar returns to the level and holds.
    if len(recent) >= 3:
        before = recent.iloc[-2]
        before_close = _num(before,"close")
        level = float(pd.to_numeric(recent.iloc[:-2]["high"], errors="coerce").max())
        if before_close > level and low <= level and close >= level:
            out.append({"name":"bullish_breakout_retest","direction":"bullish","status":"confirmed","trigger":level,"confidence":0.72})
        level = float(pd.to_numeric(recent.iloc[:-2]["low"], errors="coerce").min())
        level2 = _num(before,"close")
        if level2 < level and high >= level and close <= level:
            out.append({"name":"bearish_breakdown_retest","direction":"bearish","status":"confirmed","trigger":level,"confidence":0.72})
    return out


def analyze_price_action(history: pd.DataFrame, window: int = 3) -> dict:
    if history is None or history.empty or len(history) < 30:
        return {"status":"insufficient_history","market_structure":{"trend":"unclear","events":[]},"candles":[],"setups":[]}
    required={"open","high","low","close"}
    if not required.issubset(history.columns):
        return {"status":"missing_ohlc","market_structure":{"trend":"unclear","events":[]},"candles":[],"setups":[]}
    pivots=_pivots(history,window=window)
    return {
        "status":"analyzed" if len(pivots)>=4 else "insufficient_pivots",
        "market_structure":_market_structure(history,pivots),
        "candles":_candle_read(history),
        "setups":_breakout_retest(history),
        "pivot_count":len(pivots),
        "method":"confirmed_pivots_and_daily_close_confirmation",
        "caveat":"Rule-based price-action candidates; not proof of institutional order flow."
    }
