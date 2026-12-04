"""Conservative, explicit entry-decision gates for stock trade plans.

A high technical score is never sufficient to authorize an entry. Daily-bar
plans remain conditional; this module never emits an unconditional BUY_NOW.
"""
from __future__ import annotations

from copy import deepcopy


def _scenario(plan: dict, prefix: str, volume_ok: bool, history_ok: bool,
              quote_ok: bool, score_ok: bool) -> dict:
    reasons = []
    if not history_ok:
        reasons.append("history_not_verified")
    if not volume_ok:
        reasons.append("trade_volume_not_verified")
    if not quote_ok:
        reasons.append("live_quote_not_valid")
    if not score_ok:
        reasons.append("technical_score_unavailable")

    if reasons:
        return {
            "status": "blocked_pending_data_validation",
            "eligible_for_entry_review": False,
            "reasons": reasons,
        }

    if prefix == "pullback":
        status = plan.get("pullback_entry_status")
        low, high = plan.get("pullback_entry_low"), plan.get("pullback_entry_high")
        if status != "available" or low is None or high is None:
            return {
                "status": "wait_for_deeper_pullback",
                "eligible_for_entry_review": False,
                "reasons": ["pullback_zone_not_available"],
            }
        return {
            "status": "wait_for_pullback_confirmation",
            "eligible_for_entry_review": True,
            "entry_zone_low": low,
            "entry_zone_high": high,
            "confirmation_required": (
                "Price enters the zone and a valid reversal/close confirmation "
                "is observed; daily reference levels alone are not an entry."
            ),
            "reasons": [],
        }

    breakout_status = plan.get("breakout_status")
    if breakout_status == "close_above_resistance_needs_retest":
        return {
            "status": "wait_for_breakout_retest",
            "eligible_for_entry_review": True,
            "trigger": plan.get("breakout_trigger"),
            "retest_zone_low": plan.get("breakout_retest_zone_low"),
            "retest_zone_high": plan.get("breakout_retest_zone_high"),
            "stop_loss": plan.get("breakout_stop_loss"),
            "confirmation_required": (
                "Retest must hold and show a valid reversal; a prior close above "
                "resistance does not by itself authorize an entry."
            ),
            "reasons": [],
        }
    return {
        "status": "wait_for_close_above_breakout_trigger",
        "eligible_for_entry_review": False,
        "trigger": plan.get("breakout_trigger"),
        "retest_zone_low": plan.get("breakout_retest_zone_low"),
        "retest_zone_high": plan.get("breakout_retest_zone_high"),
        "reasons": ["breakout_close_not_confirmed"],
    }


def build_entry_decision(item: dict, plan: dict | None) -> dict:
    """Return conservative pullback/breakout decisions for one horizon plan."""
    if not isinstance(plan, dict):
        return {
            "overall_status": "blocked_no_trade_plan",
            "buy_now": False,
            "pullback": {"status": "unavailable", "eligible_for_entry_review": False,
                         "reasons": ["trade_plan_unavailable"]},
            "breakout": {"status": "unavailable", "eligible_for_entry_review": False,
                         "reasons": ["trade_plan_unavailable"]},
        }

    history_ok = item.get("history_quality_status") == "verified"
    volume_ok = item.get("volume_audit_status") == "verified"
    quote_ok = item.get("live_quote_status") == "valid"
    score_ok = item.get("score") is not None
    pullback = _scenario(plan, "pullback", volume_ok, history_ok, quote_ok, score_ok)
    breakout = _scenario(plan, "breakout", volume_ok, history_ok, quote_ok, score_ok)

    if pullback["eligible_for_entry_review"] or breakout["eligible_for_entry_review"]:
        overall = "wait_for_entry_confirmation"
    elif (pullback["status"] == "wait_for_deeper_pullback"
          or breakout["status"] == "wait_for_close_above_breakout_trigger"):
        overall = "not_a_buy_now_wait_for_setup"
    else:
        overall = "blocked_pending_data_validation"

    return {
        "overall_status": overall,
        "buy_now": False,
        "technical_score": item.get("score"),
        "signal_quality_score": item.get("signal_quality_score"),
        "data_gates": {
            "history_verified": history_ok,
            "trade_volume_verified": volume_ok,
            "live_quote_valid": quote_ok,
            "technical_score_available": score_ok,
        },
        "pullback": pullback,
        "breakout": breakout,
        "disclaimer": (
            "No automatic buy signal: wait for the stated price-action confirmation "
            "and revalidate current price, liquidity and risk before execution."
        ),
    }


def apply_trade_decisions(results: list[dict]) -> None:
    """Attach independent decisions to both trading horizons and the stock row."""
    for item in results:
        plans = item.get("trade_plan_by_horizon")
        if not isinstance(plans, dict):
            plans = {}
        decisions = {}
        for horizon, plan in plans.items():
            decision = build_entry_decision(item, plan)
            decisions[horizon] = decision
            if isinstance(plan, dict):
                plan["entry_decision"] = deepcopy(decision)
                # Label these price fields explicitly as conditional scenario data.
                plan["pullback_entry_type"] = "conditional_zone_not_order"
                plan["breakout_retest_type"] = "conditional_retest_zone_not_order"
        item["trade_decision_by_horizon"] = decisions
        short = decisions.get("short_term_1_2w")
        item["trade_decision"] = short or {
            "overall_status": "blocked_no_short_term_plan",
            "buy_now": False,
        }
