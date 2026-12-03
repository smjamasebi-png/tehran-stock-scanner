"""Create three transparent, separately ranked stock candidate lists."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


TOP_STOCKS = 20
READY_FOR_REVIEW = 10
WATCHLIST = 5
NO_ENTRY = 10

FAMILY_COLUMNS = {
    "trend": "trend_score",
    "momentum": "momentum_score",
    "participation": "participation_score",
    "trend_strength": "trend_strength_score",
}


def _valid_trade_plan(value) -> bool:
    """Accept only a currently actionable entry setup, never legacy reference levels.

    A pullback is actionable only when its explicit entry zone, stop and targets
    are present and ordered. A breakout is actionable only after a separately
    confirmed retest; merely trading above the old resistance is not enough.
    """
    if not isinstance(value, dict):
        return False

    def valid_levels(keys):
        try:
            levels = {key: float(value[key]) for key in keys}
        except (KeyError, TypeError, ValueError):
            return False
        return all(pd.notna(number) and number > 0 for number in levels.values())

    if str(value.get("pullback_entry_status", "")).lower() == "available":
        keys = (
            "pullback_entry_low", "pullback_entry_high", "pullback_stop_loss",
            "pullback_target_1_zone_low", "pullback_target_2_zone_low",
            "pullback_reward_risk_target_1",
        )
        if not valid_levels(keys):
            return False
        low, high, stop, target1, target2, rr = (
            float(value[key]) for key in keys
        )
        return (
            stop < low <= high < target1 < target2
            and rr >= 1.5
        )

    if str(value.get("breakout_status", "")).lower() == "retest_confirmed":
        keys = (
            "breakout_retest_zone_low", "breakout_retest_zone_high",
            "breakout_stop_loss", "breakout_target_1_zone_low",
            "breakout_target_2_zone_low", "breakout_reward_risk_target_1",
        )
        if not valid_levels(keys):
            return False
        low, high, stop, target1, target2, rr = (
            float(value[key]) for key in keys
        )
        return stop < low <= high < target1 < target2 and rr >= 1.5

    return False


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
    for col, default in defaults.items():
        if col not in data:
            data[col] = default

    # Expose comparable 0..100 family subscores as first-class CSV columns.
    for family, column in FAMILY_COLUMNS.items():
        def family_score(value):
            if not isinstance(value, dict):
                return None
            family_value = value.get(family)
            if isinstance(family_value, dict):
                score = family_value.get("score")
            elif family_value is not None:
                score = family_value
            else:
                score = value.get(column)
            return pd.to_numeric(pd.Series([score]), errors="coerce").iloc[0]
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
        "breakout_target_3", "breakout_reward_risk_target_3",
        "pullback_target_3", "pullback_reward_risk_target_3",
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
    # Prefer the combined score when supplied; legacy fixtures/data remain technical-ranked.
    rank_column = "composite_score" if data["composite_score"].notna().any() else "score"
    data["_ranking_score"] = data[rank_column].fillna(data["score"])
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
        if "composite_score" in result.columns:
            result["composite_score"] = result["_ranking_score"]
        else:
            result.insert(1, "composite_score", result["_ranking_score"])
        if "technical_score" not in result.columns:
            result.insert(2, "technical_score", result["score"])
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
                and _valid_trade_plan(row.get("trade_plan"))
            ), axis=1,
        )
        ready = data[ready_mask].head(READY_FOR_REVIEW).copy()
        ready_codes = set(ready.get("ins_code", pd.Series(dtype=str)).astype(str))
        watch_mask = (
            (pd.to_numeric(data["score"], errors="coerce") >= 60)
            & ~data.get("ins_code", pd.Series("", index=data.index)).astype(str).isin(ready_codes)
            & (
                data.get("rating", pd.Series("", index=data.index)).astype(str).str.lower().eq("watch")
                | data.apply(
                    lambda row: (
                        str(row.get("rating", "")).lower() == "strong"
                        and (
                            str(row.get("volume_audit_status", "")).lower() != "verified"
                            or str(row.get("history_quality_status", "")).lower() != "verified"
                            or float(row.get("history_records", 0) or 0) < 120
                            or not _valid_trade_plan(row.get("trade_plan"))
                            or float(row.get("available_points", 0)) < 75
                            or (pd.notna(row.get("composite_score")) and (
                                float(row.get("composite_score", 0)) < 70
                                or float(row.get("composite_coverage_pct", 0)) < 60
                            ))
                        )
                    ), axis=1,
                )
            )
        )
        watch = data[watch_mask].head(WATCHLIST).copy()
        # Explicit no-entry list: names failing core quality/technical gates.
        # It is not simply the overflow from capped ready/watch lists.
        no_entry_mask = (
            (pd.to_numeric(data["score"], errors="coerce") < 60)
            | ~data.get("rating", pd.Series("", index=data.index)).astype(str).str.lower().isin(["strong", "watch"])
            | (pd.to_numeric(data["available_points"], errors="coerce") < 60)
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
                "available_points": float(row["available_points"]),
                "rating": str(row.get("rating", "")),
                "family_scores": {
                    family: (float(row[column]) if pd.notna(row[column]) else None)
                    for family, column in FAMILY_COLUMNS.items()
                },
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
        "rules": {
            "ranking": "Each list is independently ranked by composite score when available, then evidence coverage and median turnover; technical score remains separately visible.",
            "score_fields": "Each CSV includes rank, composite_score, technical_score, composite coverage, pillar subscores, technical family subscores, fundamental score/status, multi-horizon scores, history years available, corporate-action adjustment status, reward/risk ratios, and reason_summary.",
            "top_20_stocks": "Highest available-pillar composite scores among scored common stocks; technical score is also shown.",
            "ready_for_entry_review_10": (
                "Score >=75, composite score >=70 with composite coverage >=60% when available, "
                "strong rating, technical evidence coverage >=75/100, "
                "verified regular-trade volume, >=120 clean history sessions, "
                "verified history quality, and a currently actionable pullback entry "
                "or a confirmed breakout retest with valid stop/target zones. "
                "Legacy reference targets and untested breakouts do not qualify. "
                "Review shortlist only; not an automatic buy signal."
            ),
            "watchlist_5": (
                "Watch-rated stocks (score >=60) and strong stocks failing composite score/coverage or awaiting "
                "verified volume, sufficient history, or an actionable entry/retest; excludes ready-list names."
                
            ),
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
