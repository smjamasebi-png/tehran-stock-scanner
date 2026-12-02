"""Create a small, privacy-safe market scan snapshot for long-term history."""
from __future__ import annotations

import argparse
import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path

STOCK_FIELDS = (
    "rank", "symbol", "ins_code", "date", "close", "score",
    "technical_score", "signal_quality_score", "signal_quality_label",
    "pullback_entry_low", "pullback_entry_high", "pullback_stop_loss",
    "pullback_target_1_zone_low", "pullback_target_1_zone_high",
    "breakout_trigger", "breakout_retest_zone_low", "breakout_retest_zone_high",
    "breakout_stop_loss", "breakout_target_1_zone_low", "breakout_target_1_zone_high",
    "breakout_target_2_zone_low", "breakout_target_2_zone_high",
    "pullback_entry_status", "breakout_status", "fundamental_status",
    "volume_audit_status", "block_trade_status", "corporate_actions_status",
)
FUND_FIELDS = (
    "symbol", "ins_code", "score", "rating", "fund_category", "date", "close",
    "return_20d_pct", "return_60d_pct", "annualized_volatility_pct",
    "max_drawdown_60d_pct", "median_turnover_20d", "nav_status",
)
PLAN_FIELDS = (
    "rank", "symbol", "close", "technical_score", "signal_quality_score",
    "entry_low", "entry_high", "breakout_trigger", "stop_loss",
    "target1_low", "target1_high", "target2_low", "target2_high",
    "rr_target1", "rr_target2", "support20", "resistance20",
    "entry_status", "volume_audit_status",
)
NO_ENTRY_FIELDS = (
    "rank", "symbol", "ins_code", "date", "close", "score",
    "technical_score", "signal_quality_score", "rating",
    "pullback_entry_status", "breakout_status", "volume_audit_status",
    "block_trade_status", "corporate_actions_status",
)
TAL_FIELDS = ("symbol", "ins_code", "marketwatch_price_status", "scanner_treatment")


def _read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _read_csv(path: Path, fields: tuple[str, ...]) -> list[dict]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [{key: row.get(key, "") for key in fields if key in (reader.fieldnames or [])}
                for row in reader]


def build_snapshot(reports_dir: str | Path, run_id: str = "",
                   commit_sha: str = "", event: str = "") -> dict:
    root = Path(reports_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"reports directory not found: {root}")

    scan = _read_json(root / "scan_summary.json")
    funds = _read_json(root / "fund_summary.json")
    investor = _read_json(root / "investor_report.json")
    if not scan and not funds:
        raise ValueError("no completed scan summary found")

    candidate_counts = scan.get("candidate_lists", {})
    if isinstance(candidate_counts, dict):
        candidate_counts = candidate_counts.get("counts", candidate_counts)

    fund_candidates = _read_csv(root / "fund_candidates.csv", FUND_FIELDS)
    snapshot = {
        "schema_version": 1,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "run_id": str(run_id),
        "event": str(event),
        "source_commit": str(commit_sha),
        "market": {
            key: scan.get(key) for key in (
                "generated_at_utc", "market_instruments", "scored_symbols",
                "strong_symbols", "watch_symbols", "insufficient_history", "errors",
            ) if key in scan
        },
        "candidate_counts": candidate_counts,
        "stock_candidates": _read_csv(root / "top_20_stocks.csv", STOCK_FIELDS),
        "ready_for_entry_review": _read_csv(root / "ready_for_entry_review_10.csv", STOCK_FIELDS),
        "no_entry_candidates": _read_csv(root / "no_entry_10.csv", NO_ENTRY_FIELDS),
        "investor_trade_plans": _read_csv(root / "investor_trade_plans.csv", PLAN_FIELDS),
        "funds": {
            key: funds.get(key) for key in (
                "generated_at_utc", "fund_units_scanned", "funds_scored",
                "strong_funds", "watch_funds", "insufficient_data", "errors", "nav_status",
            ) if key in funds
        },
        "fund_candidates": fund_candidates,
        "investor_report": {
            key: investor.get(key) for key in (
                "candidate_count", "charts_validated", "charts_expected",
                "chart_missing", "chart_errors", "limitations", "elliott_note",
            ) if key in investor
        },
        "tal_audit": _read_csv(root / "tal_instrument_audit.csv", TAL_FIELDS),
        "data_quality_notes": {
            "codal_ingestion": scan.get("codal_ingestion"),
            "stock_chart_history_recovery": scan.get("stock_chart_history_recovery"),
            "investor_chart_history_recovery": scan.get("investor_chart_history_recovery"),
            "fund_nav_status": funds.get("nav_status"),
        },
    }
    return snapshot


def write_snapshot(reports_dir: str | Path, output: str | Path,
                   run_id: str = "", commit_sha: str = "", event: str = "") -> dict:
    snapshot = build_snapshot(reports_dir, run_id, commit_sha, event)
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return {"output": str(target), "bytes": target.stat().st_size,
            "stock_candidates": len(snapshot["stock_candidates"]),
            "fund_candidates": len(snapshot["fund_candidates"]),
            "run_id": snapshot["run_id"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reports-dir", default="reports")
    parser.add_argument("--output", required=True)
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    parser.add_argument("--commit-sha", default=os.environ.get("GITHUB_SHA", ""))
    parser.add_argument("--event", default=os.environ.get("GITHUB_EVENT_NAME", ""))
    args = parser.parse_args()
    print(json.dumps(write_snapshot(args.reports_dir, args.output, args.run_id,
                                    args.commit_sha, args.event), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
