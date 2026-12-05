"""Bounded selection of candidates for raw trade-detail volume reconciliation."""
from __future__ import annotations

import pandas as pd

from data.trade_horizon_ranking import HORIZONS, score_horizon


def select_volume_audit_indices(
    results: list[dict],
    technical_limit: int = 100,
    horizon_limit: int = 25,
    max_total: int | None = None,
) -> dict:
    """Select a bounded union of technical and horizon-ranked candidates.

    Horizon scores are calculated without volume so unverified volume can never
    influence which symbols are selected for the audit that would verify it.
    Historical multi-session sampling remains a separate, smaller technical
    shortlist in the caller.
    """
    frame = pd.DataFrame(results)
    if frame.empty:
        return {
            "indices": [],
            "technical_indices": [],
            "horizon_indices": [],
            "horizon_added": 0,
        }

    if "score" not in frame:
        frame["score"] = pd.NA
    if "available_points" not in frame:
        frame["available_points"] = 0
    frame["score"] = pd.to_numeric(frame["score"], errors="coerce")
    frame["available_points"] = pd.to_numeric(
        frame["available_points"], errors="coerce"
    ).fillna(0)

    technical = frame[frame["score"].notna()].sort_values(
        ["score", "available_points"], ascending=[False, False], kind="stable"
    ).head(max(0, int(technical_limit))).index.tolist()

    horizon_candidates: list[int] = []
    for spec in HORIZONS:
        scored = []
        for index, row in frame.iterrows():
            history = row.get("_horizon_history")
            if not isinstance(history, pd.DataFrame) or history.empty:
                continue
            metrics = score_horizon(history, spec, include_volume=False)
            score = metrics.get("score")
            if score is None:
                continue
            scored.append((
                index,
                float(score),
                float(metrics.get("coverage_pct") or 0),
                float(row.get("score") or 0),
                float(row.get("available_points") or 0),
            ))
        scored.sort(key=lambda item: (item[1], item[2], item[3], item[4]), reverse=True)
        horizon_candidates.extend(item[0] for item in scored[:max(0, int(horizon_limit))])

    # Preserve technical priority, then add horizon leaders without duplicates.
    selected = list(dict.fromkeys(technical + horizon_candidates))
    cap = (
        max(0, int(max_total))
        if max_total is not None
        else max(0, int(technical_limit)) + 2 * max(0, int(horizon_limit))
    )
    selected = selected[:cap]
    selected_set = set(selected)
    horizon_selected = [
        index for index in dict.fromkeys(horizon_candidates)
        if index in selected_set
    ]
    technical_set = set(technical)
    return {
        "indices": selected,
        "technical_indices": technical,
        "horizon_indices": horizon_selected,
        "horizon_added": sum(index not in technical_set for index in horizon_selected),
    }
