"""Create three transparent, separately ranked stock candidate lists."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


TOP_STOCKS = 20
READY_FOR_REVIEW = 10
WATCHLIST = 5
NO_ENTRY = 10

# Historical holdout currently shows an inverse score/forward-return relation.
# Keep score-based entry approval disabled until independent validation passes.
SCORE_MODEL_APPROVED_FOR_ENTRY_REVIEW = False

FAMILY_COLUMNS = {
    "trend": "trend_score",
    "momentum": "momentum_score",
    "participation": "participation_score",
    "trend_strength": "trend_strength_score",
}


def _valid_trade_plan(value, lookback_sessions: int = 20) -> bool:
    """Validate a conditional breakout plan, not legacy close-reference levels."""
    if not isinstance(value, dict):
        return False
    support_key = f"support_{int(lookback_sessions)}"
    resistance_key = f"resistance_{int(lookback_sessions)}"
    required = (
        "breakout_trigger", "breakout_retest_zone_low", "breakout_retest_zone_high",
        "breakout_stop_loss", "breakout_target_1", "breakout_target_2",
        "breakout_target_3", "entry_reference", support_key, resistance_key,
    )
    try:
        levels = {key: float(value[key]) for key in required}
    except (KeyError, TypeError, ValueError):
        return False
    if not all(pd.notna(v) and v > 0 for v in levels.values()):
        return False
    return (
        levels[support_key] < levels[resistance_key]
        # Preserve the original >=0.5% headroom-to-resistance review gate.
        and levels[resistance_key] > levels["entry_reference"] * 1.005
        and levels["breakout_trigger"] > levels[resistance_key]
        and levels["breakout_stop_loss"] < levels["breakout_trigger"]
        and levels["breakout_retest_zone_low"] <= levels["breakout_retest_zone_high"]
        and levels["breakout_target_1"] > levels["breakout_trigger"]
        and levels["breakout_target_2"] > levels["breakout_target_1"]
        and levels["breakout_target_3"] > levels["breakout_target_2"]
    )


def _valid_horizon_plans(value) -> bool:
    if not isinstance(value, dict):
        return False
    return (
        _valid_trade_plan(value.get("short_term_1_2w"), 20)
        and _valid_trade_plan(value.get("medium_term_3_6m"), 120)
    )


def _parse_nested(value, expected_type=None):
    if isinstance(value, str) and value.strip():
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return None
    if expected_type is not None and not isinstance(value, expected_type):
        return None
    return value


def _prepare(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame()
    data = frame.copy()
    for col in ("score", "composite_score", "composite_coverage_pct", "available_points", "close", "median_turnover_20d"):
        if col in data:
            data[col] = pd.to_numeric(data[col], errors="coerce")
    defaults = {
        "available_points": 0, "volume_audit_status": "unavailable",
        "trade_plan": None, "trade_plan_by_horizon": None, "history_quality_status": "unavailable",
        "history_records": 0, "reasons": None, "family_scores": None,
        "fundamental_analysis": None, "composite_score": None,
        "composite_coverage_pct": 0, "composite_components": None,
        "data_integrity": None, "history_horizons": None,
        "adjustment_audit": None, "corporate_actions_status": "unverified",
        "corporate_action_feed_status": "unavailable",
    }
    defaults.update({
        "technical_components": None, "indicator_snapshot": None,
        "price_patterns": None, "price_action": None, "fibonacci": None,
        "divergences": None, "advanced_analysis": None, "money_flow": None,
        "unavailable": None, "audit": None,
    })
    for col, default in defaults.items():
        if col not in data:
            data[col] = default

    # Nested dictionaries can arrive from GitHub/CSV round-trips as JSON strings.
    object_columns = (
        "family_scores", "technical_components", "indicator_snapshot",
        "price_patterns", "price_action", "fibonacci", "divergences",
        "advanced_analysis", "money_flow", "fundamental_analysis",
        "composite_components", "data_integrity", "volume_audit", "live_quote",
        "history_horizons", "adjustment_audit", "trade_plan",
        "trade_plan_by_horizon", "audit",
    )
    for column in object_columns:
        if column in data:
            data[column] = data[column].map(lambda value: _parse_nested(value, dict))
    for column in ("reasons", "unavailable"):
        if column in data:
            data[column] = data[column].map(lambda value: _parse_nested(value, list))

    # Expose comparable 0..100 family subscores as first-class CSV columns.
    for family, column in FAMILY_COLUMNS.items():
        def family_score(value):
            if isinstance(value, dict):
                score = value.get("score")
                return pd.to_numeric(pd.Series([score]), errors="coerce").iloc[0]
            return None
        data[column] = data["family_scores"].map(family_score)

    data["fundamental_score"] = data["fundamental_analysis"].map(
        lambda value: value.get("score")
        if isinstance(value, dict) else None
    )
    data["fundamental_status"] = data["fundamental_analysis"].map(
        lambda value: value.get("status", "unavailable")
        if isinstance(value, dict) else "unavailable"
    )
    # Flatten the actionable zones for convenient spreadsheet review.
    plan_fields = (
        "pullback_entry_low", "pullback_entry_high", "pullback_stop_loss",
        "pullback_target_1_zone_low", "pullback_target_1_zone_high",
        "pullback_target_2_zone_low", "pullback_target_2_zone_high",
        "breakout_trigger", "breakout_retest_zone_low", "breakout_retest_zone_high",
        "breakout_stop_loss", "breakout_target_1_zone_low", "breakout_target_1_zone_high",
        "breakout_target_2_zone_low", "breakout_target_2_zone_high",
        "pullback_target_3", "breakout_target_3",
        "pullback_reward_risk_target_3", "breakout_reward_risk_target_3",
        "legacy_reward_risk_target_1", "legacy_reward_risk_target_2",
        "pullback_risk_per_share", "pullback_reward_risk_target_1",
        "pullback_reward_risk_target_2", "breakout_risk_per_share",
        "breakout_reward_risk_target_1", "breakout_reward_risk_target_2",
    )
    for field in plan_fields:
        data[field] = data["trade_plan"].map(
            lambda value: value.get(field) if isinstance(value, dict) else None
        )
    for field in ("pullback_entry_status", "breakout_status"):
        data[field] = data["trade_plan"].map(
            lambda value: value.get(field, "unavailable") if isinstance(value, dict) else "unavailable"
        )
    data["history_years_available"] = data["history_horizons"].map(
        lambda value: value.get("calendar_years_available") if isinstance(value, dict) else None
    )
    data["corporate_actions_status"] = data["adjustment_audit"].map(
        lambda value: value.get("status", "unverified") if isinstance(value, dict) else "unverified"
    )
    data["adjustment_event_count"] = data["adjustment_audit"].map(
        lambda value: value.get("event_count", 0) if isinstance(value, dict) else 0
    )
    for horizon in ("3m", "6m", "1y", "3y", "5y"):
        data[f"history_{horizon}_records"] = data["history_horizons"].map(
            lambda value: value.get("horizons", {}).get(horizon, {}).get("records") if isinstance(value, dict) else None
        )
        data[f"history_{horizon}_score"] = data["history_horizons"].map(
            lambda value: value.get("horizons", {}).get(horizon, {}).get("technical_score") if isinstance(value, dict) else None
        )
    data["coverage_pct"] = data["available_points"]
    data["reason_summary"] = data["reasons"].map(
        lambda values: " | ".join(str(x) for x in values)
        if isinstance(values, list) else ""
    )

    data = data[data["score"].notna() & data["available_points"].notna()].copy()
    # Composite and technical scores are currently uncalibrated diagnostics.
    # Use technical score only as a transparent display sort; never treat it as
    # a validated probability or trade edge.
    data["_ranking_score"] = data["score"]
    sort_columns = ["_ranking_score", "composite_coverage_pct", "available_points"]
    ascending = [False, False, False]
    if "median_turnover_20d" in data.columns:
        sort_columns.append("median_turnover_20d")
        ascending.append(False)
    return data.sort_values(sort_columns, ascending=ascending, kind="stable")


def _rank(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    if not result.empty:
        result.insert(0, "rank", range(1, len(result) + 1))
        # Keep each underlying score intact. The display ranking key is
        # separate so technical ordering cannot overwrite composite evidence.
        result["ranking_score"] = result["_ranking_score"]
        if "technical_score" not in result.columns:
            result["technical_score"] = result["score"]
    return result


def _csv_view(frame: pd.DataFrame) -> pd.DataFrame:
    view = frame.copy()
    if view.empty:
        return view
    for col in view.columns:
        if view[col].map(lambda x: isinstance(x, (dict, list))).any():
            view[col] = view[col].map(
                lambda x: json.dumps(x, ensure_ascii=False)
                if isinstance(x, (dict, list)) else x
            )
    return view


def build_candidate_lists(scored: pd.DataFrame, report_dir: str | Path) -> dict:
    """Write ranked top 20, up to 10 entry-review, and up to 5 watchlist names.

    Ready is a technical review gate, never an automatic buy signal.
    """
    folder = Path(report_dir)
    folder.mkdir(parents=True, exist_ok=True)
    data = _prepare(scored)

    if data.empty:
        top = ready = watch = no_entry = data.copy()
    else:
        top = data.head(TOP_STOCKS).copy()
        ready_mask = data.apply(
            lambda row: (
                float(row.get("score", 0)) >= 75
                and (pd.isna(row.get("composite_score")) or (
                    float(row.get("composite_score", 0)) >= 70
                    and float(row.get("composite_coverage_pct", 0)) >= 60
                ))
                and float(row.get("available_points", 0)) >= 75
                and str(row.get("rating", "")).lower() == "strong"
                and str(row.get("volume_audit_status", "")).lower() == "verified"
                and str(row.get("history_quality_status", "")).lower() == "verified"
                and float(row.get("history_records", 0) or 0) >= 120
                and _valid_trade_plan(row.get("trade_plan"), 20)
                and _valid_horizon_plans(row.get("trade_plan_by_horizon"))
            ), axis=1,
        )
        ready = (
            data[ready_mask].head(READY_FOR_REVIEW).copy()
            if SCORE_MODEL_APPROVED_FOR_ENTRY_REVIEW
            else data.iloc[0:0].copy()
        )
        ready_codes = set(ready.get("ins_code", pd.Series(dtype=str)).astype(str))
        # Until score validation passes, every technically scored name remains
        # a research watchlist item; none is promoted to entry review.
        watch_mask = (
            (pd.to_numeric(data["score"], errors="coerce") >= 60)
            & ~data.get("ins_code", pd.Series("", index=data.index)).astype(str).isin(ready_codes)
        )
        watch = data[watch_mask].head(WATCHLIST).copy()
        # Explicit no-entry list: names failing core quality/technical gates.
        # It is not simply the overflow from capped ready/watch lists.
        no_entry_mask = (
            (pd.to_numeric(data["score"], errors="coerce") < 60)
            | ~data.get("rating", pd.Series("", index=data.index)).astype(str).str.lower().isin(["strong", "watch"])
            | data.apply(lambda row: (
                not _valid_trade_plan(row.get("trade_plan"))
                or str(row.get("history_quality_status", "")).lower() != "verified"
                or str(row.get("volume_audit_status", "")).lower() not in {"verified", "unverified", "unavailable"}
                or float(row.get("available_points", 0) or 0) < 60
            ), axis=1)
        )
        no_entry = data[no_entry_mask].head(NO_ENTRY).copy()

    top, ready, watch, no_entry = _rank(top), _rank(ready), _rank(watch), _rank(no_entry)
    files = {
        "top_20_stocks": folder / "top_20_stocks.csv",
        "ready_for_entry_review_10": folder / "ready_for_entry_review_10.csv",
        "watchlist_5": folder / "watchlist_5.csv",
        "no_entry_10": folder / "no_entry_10.csv",
    }
    for key, frame in (("top_20_stocks", top),
                       ("ready_for_entry_review_10", ready),
                       ("watchlist_5", watch),
                       ("no_entry_10", no_entry)):
        _csv_view(frame).to_csv(files[key], index=False, encoding="utf-8-sig")

    def names(frame):
        output = []
        for _, row in frame.iterrows():
            output.append({
                "rank": int(row["rank"]),
                "symbol": str(row.get("symbol", "")),
                "ins_code": str(row.get("ins_code", "")),
                "score": float(row["score"]),
                "technical_score": float(row["score"]),
                "close": float(row["close"]) if pd.notna(row.get("close")) else None,
                "date": int(row["date"]) if pd.notna(row.get("date")) else None,
                # The investor PDF is built from this JSON list, not from the
                # CSV view. Preserve the flattened validated quote fields so
                # the downstream live-quote freshness gate can render them.
                "live_quote_status": (
                    str(row.get("live_quote_status"))
                    if pd.notna(row.get("live_quote_status")) else "not_requested"
                ),
                "live_last": float(row["live_last"]) if pd.notna(row.get("live_last")) else None,
                "live_close": float(row["live_close"]) if pd.notna(row.get("live_close")) else None,
                "live_quote_date": int(row["live_quote_date"]) if pd.notna(row.get("live_quote_date")) else None,
                "live_quote_time": int(row["live_quote_time"]) if pd.notna(row.get("live_quote_time")) else None,
                "live_quote_session_mode": (
                    str(row.get("live_quote_session_mode"))
                    if pd.notna(row.get("live_quote_session_mode")) else None
                ),
                "live_market_state": (
                    str(row.get("live_market_state"))
                    if pd.notna(row.get("live_market_state")) else None
                ),
                "live_quote_source": (
                    str(row.get("live_quote_source"))
                    if pd.notna(row.get("live_quote_source")) else None
                ),
                "live_quote_error": (
                    str(row.get("live_quote_error"))
                    if pd.notna(row.get("live_quote_error")) else None
                ),
                "signal_quality_score": float(row["signal_quality_score"]) if pd.notna(row.get("signal_quality_score")) else None,
                "signal_quality_label": str(row.get("signal_quality_label", "unavailable")),
                "breakout_status": str(row.get("breakout_status", "unknown")),
                "available_points": float(row["available_points"]),
                "rating": str(row.get("rating", "")),
                "family_scores": (
                    row.get("family_scores") if isinstance(row.get("family_scores"), dict)
                    else {
                        family: (float(row[column]) if pd.notna(row[column]) else None)
                        for family, column in FAMILY_COLUMNS.items()
                    }
                ),
                "technical_components": row.get("technical_components") if isinstance(row.get("technical_components"), dict) else None,
                "indicator_snapshot": row.get("indicator_snapshot") if isinstance(row.get("indicator_snapshot"), dict) else None,
                "reasons": row.get("reasons") if isinstance(row.get("reasons"), list) else [],
                "unavailable": row.get("unavailable") if isinstance(row.get("unavailable"), list) else [],
                "price_patterns": row.get("price_patterns") if isinstance(row.get("price_patterns"), dict) else None,
                "price_action": row.get("price_action") if isinstance(row.get("price_action"), dict) else None,
                "fibonacci": row.get("fibonacci") if isinstance(row.get("fibonacci"), dict) else None,
                "divergences": row.get("divergences") if isinstance(row.get("divergences"), dict) else None,
                "advanced_analysis": row.get("advanced_analysis") if isinstance(row.get("advanced_analysis"), dict) else None,
                "money_flow": row.get("money_flow") if isinstance(row.get("money_flow"), dict) else None,
                "fundamental_analysis": row.get("fundamental_analysis") if isinstance(row.get("fundamental_analysis"), dict) else None,
                "fundamental_score": (
                    float(row["fundamental_score"])
                    if pd.notna(row["fundamental_score"]) else None
                ),
                "fundamental_status": str(row.get("fundamental_status", "unavailable")),
                "composite_score": float(row["composite_score"]) if pd.notna(row.get("composite_score")) else None,
                "composite_coverage_pct": float(row.get("composite_coverage_pct", 0)),
                "composite_components": row.get("composite_components") if isinstance(row.get("composite_components"), dict) else None,
                "data_integrity": row.get("data_integrity") if isinstance(row.get("data_integrity"), dict) else None,
                "volume_audit_status": str(row.get("volume_audit_status", "")),
                "volume_audit": row.get("volume_audit") if isinstance(row.get("volume_audit"), dict) else None,
                "block_trade_status": str(row.get("block_trade_status", "not_assessed")),
                "live_execution_status": str(row.get("live_execution_status", "not_checked")),
                "live_quote": row.get("live_quote") if isinstance(row.get("live_quote"), dict) else None,
                "history_quality_status": str(row.get("history_quality_status", "")),
                "history_years_available": row.get("history_years_available"),
                "history_horizons": row.get("history_horizons") if isinstance(row.get("history_horizons"), dict) else None,
                "corporate_actions_status": str(row.get("corporate_actions_status", "unverified")),
                "corporate_action_feed_status": str(row.get("corporate_action_feed_status", "unavailable")),
                "adjustment_audit": row.get("adjustment_audit") if isinstance(row.get("adjustment_audit"), dict) else None,
                "reason_summary": str(row.get("reason_summary", "")),
                "trade_plan": row.get("trade_plan")
                if isinstance(row.get("trade_plan"), dict) else None,
                "trade_plan_by_horizon": row.get("trade_plan_by_horizon")
                if isinstance(row.get("trade_plan_by_horizon"), dict) else {},
            })
        return output

    return {
        "score_governance": {
            "status": "not_approved_for_entry_review",
            "entry_review_enabled": SCORE_MODEL_APPROVED_FOR_ENTRY_REVIEW,
            "reason": "Recent same-date cross-sectional holdout showed negative score/forward-return association across 5/10/20-session horizons.",
        },
        "rules": {
            "ranking": "Research-only display sort by technical score, then evidence coverage and median turnover; composite score is visible but not used for ranking because chronological holdout validation failed.",
            "score_fields": "Each CSV includes rank, closing price, composite_score, technical_score, signal-quality score/label, composite coverage, pillar subscores, technical family subscores, fundamental score/status, multi-horizon scores, volume/corporate-action audit status, history years available, three-target reward/risk ratios, and reason_summary.",
            "top_20_stocks": "Top technical-score research candidates among scored common stocks; neither technical nor composite score is a calibrated probability or validated trading edge.",
            "ready_for_entry_review_10": "DISABLED: score/return relationship failed chronological holdout validation; no candidate is approved for entry review until a new independent validation passes.",
            "watchlist_5": "Up to five research-only candidates with technical score >=60. This is not a buy list; entry approval is disabled pending score-model validation.",
            "fundamentals": "Missing or non-comparable Codal fundamentals remain unavailable/null and do not reduce technical scores.",
        },
        "counts": {
            "top_20_stocks": int(len(top)),
            "ready_for_entry_review_10": int(len(ready)),
            "watchlist_5": int(len(watch)),
            "no_entry_10": int(len(no_entry)),
        },
        "files": {key: str(path) for key, path in files.items()},
        "lists": {
            "top_20_stocks": names(top),
            "ready_for_entry_review_10": names(ready),
            "watchlist_5": names(watch),
            "no_entry_10": names(no_entry),
        },
    }
