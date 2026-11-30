"""Unit-aware, conservative fundamental analytics for normalized Codal statements.

The engine refuses to calculate or score ratios unless the caller explicitly
confirms matching units, currencies, consolidation basis and reporting periods.
It is an analytical diagnostic; weights require separate out-of-sample validation.
"""
from __future__ import annotations

import math


REQUIRED_CURRENT = (
    "revenue", "operating_profit", "net_profit", "total_assets",
    "total_liabilities", "equity", "operating_cash_flow",
)
REQUIRED_PRIOR = ("revenue", "operating_profit", "net_profit", "equity")


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _compatibility(current: dict, prior: dict) -> list[str]:
    issues = []
    for key in ("unit", "currency", "consolidation", "period_months"):
        if current.get(key) in (None, "") or prior.get(key) in (None, ""):
            issues.append(f"missing_{key}")
        elif current.get(key) != prior.get(key):
            issues.append(f"mismatched_{key}")
    if not current.get("period_end") or not prior.get("period_end"):
        issues.append("missing_period_end")
    if current.get("units_verified") is not True or prior.get("units_verified") is not True:
        issues.append("units_not_verified")
    if current.get("periods_verified") is not True or prior.get("periods_verified") is not True:
        issues.append("periods_not_verified")
    return issues


def score_financial_statements(current: dict, prior: dict) -> dict:
    """Calculate comparable YoY metrics and a transparent 0..100 diagnostic."""
    if not isinstance(current, dict) or not isinstance(prior, dict):
        return {"status": "invalid_input", "score": None, "issues": ["statements_must_be_dicts"]}
    issues = _compatibility(current, prior)
    now = {k: _number(current.get(k)) for k in REQUIRED_CURRENT}
    before = {k: _number(prior.get(k)) for k in REQUIRED_PRIOR}
    issues.extend(f"missing_or_invalid_current_{k}" for k, v in now.items() if v is None)
    issues.extend(f"missing_or_invalid_prior_{k}" for k, v in before.items() if v is None)
    if now["total_assets"] is not None and now["total_assets"] <= 0:
        issues.append("nonpositive_total_assets")
    if now["equity"] is not None and now["equity"] <= 0:
        issues.append("nonpositive_equity")
    if before["equity"] is not None and before["equity"] <= 0:
        issues.append("nonpositive_prior_equity")
    if issues:
        return {"status": "not_comparable", "score": None, "issues": sorted(set(issues))}

    def growth(key):
        base = before[key]
        return (now[key] / base - 1) * 100 if base > 0 else None

    metrics = {
        "revenue_growth_pct": growth("revenue"),
        "operating_profit_growth_pct": growth("operating_profit"),
        "net_profit_growth_pct": growth("net_profit"),
        "operating_margin_pct": now["operating_profit"] / now["revenue"] * 100 if now["revenue"] > 0 else None,
        "net_margin_pct": now["net_profit"] / now["revenue"] * 100 if now["revenue"] > 0 else None,
        "debt_to_assets_pct": now["total_liabilities"] / now["total_assets"] * 100,
        "roe_pct": now["net_profit"] / ((now["equity"] + before["equity"]) / 2) * 100,
        "operating_cash_to_net_profit": now["operating_cash_flow"] / now["net_profit"] if now["net_profit"] > 0 else None,
    }
    growth_points = 0
    for key in ("revenue_growth_pct", "operating_profit_growth_pct", "net_profit_growth_pct"):
        value = metrics[key]
        growth_points += 10 if value is not None and value >= 20 else 5 if value is not None and value > 0 else 0
    op_margin = metrics["operating_margin_pct"]
    net_margin = metrics["net_margin_pct"]
    profitability_points = (
        (15 if op_margin >= 20 else 10 if op_margin >= 10 else 5 if op_margin > 0 else 0)
        + (10 if net_margin >= 10 else 5 if net_margin >= 5 else 0)
    )
    debt = metrics["debt_to_assets_pct"]
    balance_points = 20 if debt <= 30 else 15 if debt <= 50 else 10 if debt <= 70 else 5
    roe = metrics["roe_pct"]
    roe_points = 15 if roe >= 20 else 10 if roe >= 12 else 5 if roe >= 5 else 0
    cash = metrics["operating_cash_to_net_profit"]
    cash_points = 10 if cash is not None and cash >= 1 else 5 if cash is not None and cash >= 0.5 else 0
    components = {
        "growth": growth_points, "profitability": profitability_points,
        "balance_sheet": balance_points, "roe": roe_points, "cash_quality": cash_points,
    }
    return {
        "status": "calculated_diagnostic",
        "score": int(sum(components.values())),
        "components": components,
        "metrics": {k: round(v, 3) if v is not None else None for k, v in metrics.items()},
        "provenance": {
            "unit": current["unit"], "currency": current["currency"],
            "consolidation": current["consolidation"],
            "period_months": current["period_months"],
            "current_period_end": current["period_end"],
            "prior_period_end": prior["period_end"],
            "current_audited": current.get("audited"),
            "prior_audited": prior.get("audited"),
        },
        "scoring_note": "Heuristic diagnostic only; not included in production ranking until validated out-of-sample.",
    }


def compare_monthly_product_activity(
    current_rows: list[dict], prior_rows: list[dict], *,
    units_verified: bool, periods_verified: bool,
) -> dict:
    """Compare production/sales quantities and rates only on verified comparable periods."""
    if not units_verified or not periods_verified:
        return {
            "status": "not_comparable", "products": [],
            "issues": ["units_and_periods_must_be_verified"],
        }
    if not isinstance(current_rows, list) or not isinstance(prior_rows, list):
        return {"status": "invalid_input", "products": []}
    old = {str(x.get("product", "")).strip(): x for x in prior_rows if x.get("product")}
    output = []
    for row in current_rows:
        name = str(row.get("product", "")).strip()
        if not name or name not in old:
            continue
        previous = old[name]
        item = {"product": name}
        for field in ("production_quantity", "sales_quantity", "sales_amount", "sales_rate"):
            a, b = _number(row.get(field)), _number(previous.get(field))
            item[field] = a
            item[f"{field}_growth_pct"] = round((a / b - 1) * 100, 3) if a is not None and b is not None and b > 0 else None
        output.append(item)
    return {
        "status": "compared" if output else "no_matching_products",
        "products": output,
        "note": "Comparable periods and units were explicitly confirmed by the caller.",
    }
