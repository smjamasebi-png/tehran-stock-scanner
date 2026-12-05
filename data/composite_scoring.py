"""Transparent multi-pillar composite scoring for Tehran stock candidates."""
from __future__ import annotations
import math

WEIGHTS = {
    "technical_indicators": 40.0,
    "structure_and_patterns": 15.0,
    "relative_strength_and_regime": 10.0,
    "participation_and_flow": 10.0,
    "fundamentals": 20.0,
    "risk_efficiency": 5.0,
}
TOTAL_WEIGHT = sum(WEIGHTS.values())

def _finite(value):
    try:
        x = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return x if math.isfinite(x) else None

def _clamp(value, low=0.0, high=100.0):
    return max(low, min(high, float(value)))

def _direction(value):
    value = str(value or "").lower()
    if value in {"bullish", "up", "positive"}: return 100.0
    if value in {"bearish", "down", "negative"}: return 0.0
    if value in {"mixed", "neutral", "sideways"}: return 50.0
    return None

def _mean(values):
    clean = [(float(v), float(w)) for v, w in values if _finite(v) is not None and w > 0]
    return sum(v*w for v,w in clean)/sum(w for _,w in clean) if clean else None

def _structure(item):
    parts=[]
    patterns=item.get("price_patterns") or {}
    candidates=(patterns.get("elliott",[])+patterns.get("classical",[])) if isinstance(patterns,dict) else []
    ps=[]
    for p in candidates:
        if not isinstance(p,dict) or str(p.get("status","")).lower() in {"invalidated","failed"}: continue
        d=_direction(p.get("direction")); c=_finite(p.get("confidence"))
        if d is not None and c is not None: ps.append((d,max(.1,_clamp(c,0,1))))
    if ps: parts.append((_mean(ps),2.0))
    pa=item.get("price_action") or {}
    ms=pa.get("market_structure",{}) if isinstance(pa,dict) else {}
    d=_direction(ms.get("trend") if isinstance(ms,dict) else None)
    if d is not None: parts.append((d,1.5))
    setups=pa.get("setups",[]) if isinstance(pa,dict) else []
    setup_scores=[(_direction(s.get("direction")),1.0 if s.get("status")=="confirmed" else .5)
                  for s in setups if isinstance(s,dict) and _direction(s.get("direction")) is not None]
    if setup_scores: parts.append((_mean(setup_scores),1.0))
    div=item.get("divergences") or {}
    div_scores=[(_direction(s.get("direction")),1.0) for s in div.get("signals",[])
                if isinstance(s,dict) and s.get("status")=="confirmed" and _direction(s.get("direction")) is not None] if isinstance(div,dict) else []
    if div_scores: parts.append((_mean(div_scores),1.0))
    advanced=item.get("advanced_analysis") or {}
    vp=advanced.get("volume_profile",{}) if isinstance(advanced,dict) else {}
    close=_finite(item.get("close"))
    if isinstance(vp,dict) and vp.get("status")=="ok" and close is not None:
        poc=_finite(vp.get("poc")); val=_finite(vp.get("value_area_low")); vah=_finite(vp.get("value_area_high"))
        if poc is not None and val is not None and vah is not None and val<=vah:
            if close>vah: vp_score=70.0
            elif close<val: vp_score=30.0
            else: vp_score=55.0 if close>=poc else 45.0
            parts.append((vp_score,.3))
    fib=item.get("fibonacci") or {}
    fd=_direction(fib.get("direction") if isinstance(fib,dict) else None)
    if fd is not None and isinstance(fib,dict) and fib.get("status")=="analyzed":
        parts.append((fd,.5 if fib.get("confluence") else .2))
    return _mean(parts)

def _market(item):
    adv=item.get("advanced_analysis") or {}; parts=[]
    mtf=adv.get("multi_timeframe",{}) if isinstance(adv,dict) else {}
    for key in ("weekly","monthly"):
        b=mtf.get(key,{}) if isinstance(mtf,dict) else {}
        d=_direction(b.get("trend")) if isinstance(b,dict) and b.get("status")=="ok" else None
        if d is not None: parts.append((d,1.0))
    rel=adv.get("relative_strength",{}) if isinstance(adv,dict) else {}
    benches=rel.get("benchmarks",{}) if isinstance(rel,dict) else {}
    for b in benches.values() if isinstance(benches,dict) else []:
        wins=b.get("windows",{}) if isinstance(b,dict) else {}
        for w in ("20","60"):
            v=wins.get(w) if isinstance(wins,dict) else None
            excess=_finite(v.get("excess_return_pct")) if isinstance(v,dict) else None
            if excess is not None: parts.append((_clamp(50+excess*10),1.0))
    breadth=adv.get("market_breadth", {}) if isinstance(adv,dict) else {}
    if isinstance(breadth,dict) and breadth.get("status")=="ok":
        sector=breadth.get("sector_breadth",{})
        code=str(item.get("industry_code","")).strip()
        sector_row=sector.get(code) if isinstance(sector,dict) and code else None
        advance=(sector_row.get("advance_pct") if isinstance(sector_row,dict) else breadth.get("advance_pct"))
        advance=_finite(advance)
        if advance is not None: parts.append((_clamp(advance),1.0))
    return _mean(parts)

def _participation(item):
    parts=[]
    fam=item.get("family_scores") or {}
    p=fam.get("participation",{}) if isinstance(fam,dict) else {}
    v=_finite(p.get("score")) if isinstance(p,dict) else None
    if v is not None: parts.append((v,2.0))
    flow=item.get("money_flow") or {}
    if isinstance(flow,dict) and flow.get("status")=="available":
        net=_finite(flow.get("individual_net_share_of_total_volume_pct"))
        power=_finite(flow.get("individual_buy_power_ratio"))
        if net is not None: parts.append((_clamp(50+net*5),1.0))
        if power is not None and power>0: parts.append((_clamp(50+math.log(power)*25),1.0))
    return _mean(parts)

def _risk(item):
    adv=item.get("advanced_analysis") or {}; r=adv.get("risk",{}) if isinstance(adv,dict) else {}
    if not isinstance(r,dict) or r.get("status")!="ok": return None
    parts=[]
    vol=_finite(r.get("annualized_volatility_pct")); dd=_finite(r.get("max_drawdown_60d_pct"))
    if vol is not None: parts.append((_clamp(100-max(0,vol-20)*1.2),1))
    if dd is not None: parts.append((_clamp(100+min(0,dd)*1.5),1))
    return _mean(parts)

def calculate_composite_score(item: dict) -> dict:
    fundamental_block=item.get("fundamental_analysis") or {}
    fundamental=(_finite(fundamental_block.get("score")) if isinstance(fundamental_block,dict)
                 and str(fundamental_block.get("status","")).lower() in {"scored","verified","ok"} else None)
    pillars={
        "technical_indicators":_finite(item.get("score")),
        "structure_and_patterns":_structure(item),
        "relative_strength_and_regime":_market(item),
        "participation_and_flow":_participation(item),
        "fundamentals":_clamp(fundamental) if fundamental is not None else None,
        "risk_efficiency":_risk(item),
    }
    available=[(v,WEIGHTS[k]) for k,v in pillars.items() if v is not None]
    coverage=sum(w for _,w in available)/TOTAL_WEIGHT*100
    score=_mean(available)
    integrity={
        "history_quality":item.get("history_quality_status","unavailable"),
        "volume_reconciliation":item.get("volume_audit_status","not_checked"),
        "historical_volume_reconciliation":item.get("historical_volume_audit_status","not_requested"),
        "block_trades":item.get("block_trade_status","not_assessed"),
        "corporate_actions_adjustment":item.get("corporate_actions_status","not_verified"),
        "fundamental_statements":fundamental_block.get("status","unavailable") if isinstance(fundamental_block,dict) else "unavailable",
    }
    return {
        "composite_score":round(score,2) if score is not None else None,
        "composite_coverage_pct":round(coverage,1),
        "composite_rating":"strong" if score is not None and score>=75 and coverage>=60 else "watch" if score is not None and score>=60 and coverage>=40 else "weak_or_insufficient" if score is not None else "unavailable",
        "composite_components":{k:{"score":round(v,2) if v is not None else None,"weight_pct":WEIGHTS[k],"status":"available" if v is not None else "unavailable"} for k,v in pillars.items()},
        "data_integrity":integrity,
        "composite_method":"weighted_available_pillars_v1; missing pillars excluded; provisional weights require walk-forward validation",
    }
