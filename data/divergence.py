"""Regular and hidden divergence detection using confirmed price pivots."""
from __future__ import annotations
import math
import pandas as pd
from data.price_patterns import _pivots

OSCILLATORS=("RSI_14","MACD_HIST","MFI_14")

def analyze_divergences(history: pd.DataFrame, indicators: pd.DataFrame | None=None,
                        pivots: list[dict] | None=None, window: int=3,
                        max_pivot_age: int=20) -> dict:
    """Compare the last two confirmed highs/lows against aligned oscillators."""
    empty={"status":"insufficient_pivots","signals":[],"method":"confirmed_price_pivots"}
    if history is None or history.empty or not {"high","low","close"}.issubset(history.columns):
        return {**empty,"status":"missing_ohlc"}
    data=history.reset_index(drop=True)
    osc=(indicators.reset_index(drop=True) if indicators is not None else data)
    if len(osc)!=len(data):
        return {**empty,"status":"indicator_history_mismatch"}
    points=list(pivots) if pivots is not None else _pivots(data,window=window)
    valid=[]
    for p in points:
        try:
            i,price,kind=int(p["index"]),float(p["price"]),str(p["kind"])
        except (KeyError,TypeError,ValueError):
            continue
        if 0<=i<len(data) and math.isfinite(price) and price>0 and kind in {"H","L"}:
            valid.append({"index":i,"price":price,"kind":kind})
    signals=[]
    definitions={
        "L":(("regular_bullish","bullish",lambda p1,p2,o1,o2:p2<p1 and o2>o1),
             ("hidden_bullish","bullish",lambda p1,p2,o1,o2:p2>p1 and o2<o1)),
        "H":(("regular_bearish","bearish",lambda p1,p2,o1,o2:p2>p1 and o2<o1),
             ("hidden_bearish","bearish",lambda p1,p2,o1,o2:p2<p1 and o2>o1)),
    }
    for kind in ("L","H"):
        same=[p for p in valid if p["kind"]==kind]
        if len(same)<2: continue
        first,second=same[-2:]
        age=len(data)-1-second["index"]
        if age<0 or age>max_pivot_age: continue
        for osc_name in OSCILLATORS:
            if osc_name not in osc.columns: continue
            o1=pd.to_numeric(pd.Series([osc.iloc[first["index"]][osc_name]]),errors="coerce").iloc[0]
            o2=pd.to_numeric(pd.Series([osc.iloc[second["index"]][osc_name]]),errors="coerce").iloc[0]
            if pd.isna(o1) or pd.isna(o2) or not (math.isfinite(float(o1)) and math.isfinite(float(o2))): continue
            for name,direction,condition in definitions[kind]:
                if condition(first["price"],second["price"],float(o1),float(o2)):
                    signals.append({
                        "name":name,"direction":direction,"oscillator":osc_name,
                        "status":"confirmed","pivot_1":{"index":first["index"],"price":first["price"],"oscillator":float(o1)},
                        "pivot_2":{"index":second["index"],"price":second["price"],"oscillator":float(o2)},
                        "bars_since_confirmation":age,
                    })
    return {"status":"analyzed","signals":signals,"method":"confirmed_price_pivots",
            "notes":["Regular bullish/bearish divergences indicate possible reversal, not certainty.",
                     "Hidden bullish/bearish divergences may indicate trend continuation.",
                     "Pivot confirmation is delayed by the right-side window; signal age is measured from the second pivot."]}
