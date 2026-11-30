"""Create three transparent, separate stock candidate lists from a scored scan."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


TOP_STOCKS = 20
READY_FOR_REVIEW = 10
WATCHLIST = 5


def _valid_trade_plan(value) -> bool:
    if not isinstance(value, dict):
        return False
    required = ("entry_reference", "support_20", "resistance_20",
                "stop_loss_reference", "target_1_2R", "target_2_3R")
    try:
        levels = {key: float(value[key]) for key in required}
    except (KeyError, TypeError, ValueError):
        return False
    return (
        all(pd.notna(v) and v > 0 for v in levels.values())
        and levels["support_20"] < levels["entry_reference"]
        # A nearby/overhead 20-session resistance is not a clean entry setup.
        # Require at least 0.5% headroom; breakout setups need a separate
        # confirmation/retest rule rather than being auto-labelled ready.
        and levels["resistance_20"] > levels["entry_reference"] * 1.005
        and levels["stop_loss_reference"] < levels["entry_reference"]
        and levels["target_1_2R"] > levels["entry_reference"]
        and levels["target_2_3R"] > levels["target_1_2R"]
    )


def _prepare(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame()
    data = frame.copy()
    for col in ("score", "available_points", "close"):
        if col in data:
            data[col] = pd.to_numeric(data[col], errors="coerce")
    if "available_points" not in data:
        data["available_points"] = 0
    if "volume_audit_status" not in data:
        data["volume_audit_status"] = "unavailable"
    if "trade_plan" not in data:
        data["trade_plan"] = None
    if "history_quality_status" not in data:
        data["history_quality_status"] = "unavailable"
    if "history_records" not in data:
        data["history_records"] = 0
    data = data[data["score"].notna() & data["available_points"].notna()].copy()
    return data.sort_values(
        ["score", "available_points"], ascending=[False, False], kind="stable"
    )


def _csv_view(frame: pd.DataFrame) -> pd.DataFrame:
    view = frame.copy()
    if view.empty:
        return view
    for col in view.columns:
        if view[col].map(lambda x: isinstance(x, (dict, list))).any():
            view[col] = view[col].map(
                lambda x: json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else x
            )
    return view


def build_candidate_lists(scored: pd.DataFrame, report_dir: str | Path) -> dict:
    """Write top 20, up to 10 entry-review candidates, and up to 5 watchlist names.

    "Ready" is deliberately a technical review gate, not a buy signal: strong
    score, >=75 points of evidence coverage, verified regular-trade volume,
    and coherent mechanical stop/target references are all required.
    """
    folder = Path(report_dir)
    folder.mkdir(parents=True, exist_ok=True)
    data = _prepare(scored)

    if data.empty:
        top = data
        ready = data
        watch = data
    else:
        top = data.head(TOP_STOCKS).copy()
        ready_mask = data.apply(
            lambda row: (
                float(row.get("score", 0)) >= 75
                and float(row.get("available_points", 0)) >= 75
                and str(row.get("rating", "")).lower() == "strong"
                and str(row.get("volume_audit_status", "")).lower() == "verified"
                and str(row.get("history_quality_status", "")).lower() == "verified"
                and float(row.get("history_records", 0) or 0) >= 120
                and _valid_trade_plan(row.get("trade_plan"))
            ),
            axis=1,
        )
        ready = data[ready_mask].head(READY_FOR_REVIEW).copy()
        ready_codes = set(ready.get("ins_code", pd.Series(dtype=str)).astype(str))
        # Watch names include ordinary watch-rated shares and strong shares
        # awaiting volume/level confirmation; never duplicate the ready list.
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
                        )
                    ),
                    axis=1,
                )
            )
        )
        watch = data[watch_mask].head(WATCHLIST).copy()

    files = {
        "top_20_stocks": folder / "top_20_stocks.csv",
        "ready_for_entry_review_10": folder / "ready_for_entry_review_10.csv",
        "watchlist_5": folder / "watchlist_5.csv",
    }
    for key, frame in (("top_20_stocks", top), ("ready_for_entry_review_10", ready),
                       ("watchlist_5", watch)):
        _csv_view(frame).to_csv(files[key], index=False, encoding="utf-8-sig")

    def names(frame):
        return [
            {
                "symbol": str(row.get("symbol", "")),
                "ins_code": str(row.get("ins_code", "")),
                "score": float(row["score"]),
                "available_points": float(row["available_points"]),
                "rating": str(row.get("rating", "")),
                "volume_audit_status": str(row.get("volume_audit_status", "")),
                "trade_plan": row.get("trade_plan") if isinstance(row.get("trade_plan"), dict) else None,
            }
            for _, row in frame.iterrows()
        ]

    return {
        "rules": {
            "top_20_stocks": "Highest technical scores among scored common stocks.",
            "ready_for_entry_review_10": (
                "Score >=75, rating strong, evidence coverage >=75/100, "
                "regular-trade volume audit verified, >=120 clean history sessions, " 
                "verified history quality, and at least 0.5% room to prior resistance. "
                "This is a review shortlist, not an automatic buy signal."
            ),
            "watchlist_5": (
                "Watch-rated stocks (score >=60) and strong stocks awaiting "
                "verified volume, sufficient coverage, or valid trade levels; excludes ready-list names."
            ),
        },
        "counts": {
            "top_20_stocks": int(len(top)),
            "ready_for_entry_review_10": int(len(ready)),
            "watchlist_5": int(len(watch)),
        },
        "files": {key: str(path) for key, path in files.items()},
        "lists": {
            "top_20_stocks": names(top),
            "ready_for_entry_review_10": names(ready),
            "watchlist_5": names(watch),
        },
    }
