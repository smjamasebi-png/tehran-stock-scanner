"""Confirmed-swing Fibonacci retracement, extension and time references."""
from __future__ import annotations
import math
import pandas as pd
from data.price_patterns import _pivots

RETRACEMENTS=(0.236,0.382,0.5,0.618,0.786)
EXTENSIONS=(1.272,1.618,2.618)
TIME_RATIOS=(1.0,1.618,2.618)

def analyze_fibonacci(history: pd.DataFrame, pivots: list[dict] | None=None, window: int=3) -> dict:
    empty={"status":"insufficient_pivots","direction":None,"anchors":None,"retracements":[],"extensions":[],"time_projections":[],"confluence":[],"method":"confirmed_swing_pivots"}
    if history is None or history.empty or not {"high","low","close"}.issubset(history.columns):
        return {**empty,"status":"missing_ohlc"}
    points=list(pivots) if pivots is not None else _pivots(history,window=window)
    clean=[]
    for p in points:
        try:
            i,price,kind=int(p["index"]),float(p["price"]),str(p["kind"])
        except (KeyError,TypeError,ValueError):
            continue
        if i>=0 and math.isfinite(price) and price>0 and kind in {"H","L"}:
            item={"index":i,"price":price,"kind":kind}
            if clean and clean[-1]["kind"]==kind:
                better=price>clean[-1]["price"] if kind=="H" else price<clean[-1]["price"]
                if better: clean[-1]=item
            else: clean.append(item)
    if len(clean)<2: return empty
    # Prefer an impulse plus its confirmed pullback (A-B-C) when available.
    # Otherwise fall back to the latest confirmed swing (A-B).
    x=y=z=None
    if len(clean)>=3:
        x,y,z=clean[-3:]
    bullish_abc=(x is not None and (x["kind"],y["kind"],z["kind"])==("L","H","L")
                 and y["price"]>x["price"] and x["price"]<z["price"]<y["price"])
    bearish_abc=(x is not None and (x["kind"],y["kind"],z["kind"])==("H","L","H")
                 and x["price"]>y["price"] and y["price"]<z["price"]<x["price"])
    if bullish_abc or bearish_abc:
        a,b=x,y
        direction="bullish" if bullish_abc else "bearish"
        current_pivot=z
    else:
        a,b=clean[-2:]
        bullish=a["kind"]=="L" and b["kind"]=="H" and b["price"]>a["price"]
        bearish=a["kind"]=="H" and b["kind"]=="L" and b["price"]<a["price"]
        if not (bullish or bearish): return empty
        direction="bullish" if bullish else "bearish"
        current_pivot=b
    close=pd.to_numeric(history["close"],errors="coerce").iloc[-1]
    if pd.isna(close) or close<=0: return {**empty,"status":"invalid_latest_close"}
    start_price,end_price=a["price"],b["price"]
    span=abs(end_price-start_price)
    retr=[]
    for ratio in RETRACEMENTS:
        level=end_price-span*ratio if direction=="bullish" else end_price+span*ratio
        retr.append({"ratio":ratio,"level":round(level,4),"distance_pct":round((float(close)/level-1)*100,2)})
    ext,times=[],[]
    if bullish_abc or bearish_abc:
        origin=current_pivot["price"]
        for ratio in EXTENSIONS:
            ext.append({"ratio":ratio,"level":round(origin+(span*ratio if direction=="bullish" else -span*ratio),4)})
        duration=b["index"]-a["index"]
        if duration>0:
            for ratio in TIME_RATIOS:
                projected=current_pivot["index"]+max(1,round(duration*ratio))
                times.append({"ratio":ratio,"projected_bar_index":projected,"bars_from_latest_confirmed_pivot":projected-current_pivot["index"]})
    anchors={"start_index":a["index"],"start_price":start_price,
             "end_index":b["index"],"end_price":end_price,
             "pullback_index":current_pivot["index"] if (bullish_abc or bearish_abc) else None,
             "pullback_price":current_pivot["price"] if (bullish_abc or bearish_abc) else None}
    confluence=[{"type":"retracement","ratio":r["ratio"],"level":r["level"],"within_pct":1.5} for r in retr if abs(float(close)-r["level"])/r["level"]<=0.015]
    return {"status":"analyzed","direction":direction,"anchors":{"start_index":a["index"],"start_price":start,"end_index":b["index"],"end_price":end},"retracements":retr,"extensions":ext,"time_projections":times,"confluence":confluence,"method":"confirmed_swing_pivots","caveat":"Reference zones only; time projections are bar-index estimates, not dates or independent signals."}
