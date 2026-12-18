"""Generate the optional investor-facing charts and Persian PDF from a completed scan.

This command is intentionally separate from scanner.py: report failures must never
change the result of the core market scan.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from data.indicators import calculate_indicators
from data.investor_presentation import generate_investor_pack
from data.investor_pdf import generate_investor_pdf
from data.market_data import get_daily_history
from scanner import MIN_HISTORY, prepare_valid_history


def select_top_candidates(summary: dict, limit: int = 20) -> list[dict]:
    """Return unique top-ranked stock candidates, preserving ranking order."""
    candidate_lists = summary.get("candidate_lists", {})
    lists = candidate_lists.get("lists", {}) if isinstance(candidate_lists, dict) else {}
    candidates = lists.get("top_20_stocks", []) if isinstance(lists, dict) else []
    selected: list[dict] = []
    if int(limit) <= 0:
        return selected
    seen: set[str] = set()
    for candidate in candidates if isinstance(candidates, list) else []:
        if not isinstance(candidate, dict):
            continue
        code = str(candidate.get("ins_code", "")).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        selected.append(candidate)
        if len(selected) >= max(0, int(limit)):
            break
    return selected


def generate_report(report_dir: str | Path = "reports", history_fetcher: Callable | None = None) -> dict:
    """Build the top-20 investor pack using fresh daily histories."""
    root = Path(report_dir)
    summary_path = root / "scan_summary.json"
    if not summary_path.is_file():
        raise FileNotFoundError(f"Core scan summary is missing: {summary_path}")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if not isinstance(summary, dict):
        raise ValueError("scan_summary.json must contain a JSON object")

    candidates = select_top_candidates(summary, limit=20)
    fetch_history = history_fetcher or get_daily_history
    history_cache: dict = {}
    errors: list[dict] = []
    for candidate in candidates:
        code = str(candidate.get("ins_code", "")).strip()
        symbol = str(candidate.get("symbol", code))
        try:
            print(f"INVESTOR_REPORT_HISTORY_START: {symbol}", flush=True)
            raw = fetch_history(code, pause=0, preserve_invalid=True)
            valid, audit = prepare_valid_history(raw)
            if len(valid) >= MIN_HISTORY:
                history_cache[code] = calculate_indicators(valid)
            else:
                errors.append({
                    "symbol": symbol,
                    "ins_code": code,
                    "records": int(len(valid)),
                    "history_audit": audit,
                    "error": "insufficient_valid_history",
                })
        except Exception as exc:
            errors.append({
                "symbol": symbol,
                "ins_code": code,
                "error": f"{type(exc).__name__}: {exc}",
            })
        finally:
            print(f"INVESTOR_REPORT_HISTORY_END: {symbol}", flush=True)

    pack = generate_investor_pack(candidates, history_cache, root)
    pdf = generate_investor_pdf(root)

    candidate_count = len(candidates)
    histories_recovered = len(history_cache)
    charts_expected = int(pack.get("charts_expected", candidate_count) or 0)
    charts_generated = int(pack.get("charts_generated", 0) or 0)
    charts_validated = int(pack.get("charts_validated", 0) or 0)
    charts_missing = int(pack.get("charts_missing", 0) or 0)
    charts_failed = int(pack.get("charts_failed", 0) or 0)
    pdf_cards = int(pdf.get("candidate_cards", 0) or 0)

    # A non-empty PDF is not sufficient: a report with missing histories,
    # absent/invalid charts, missing candidate cards, or an unreadable
    # fallback font must never be published as the latest investor report.
    report_complete = (
        candidate_count > 0
        and histories_recovered == candidate_count
        and not errors
        and charts_expected == candidate_count
        and charts_generated == candidate_count
        and charts_validated == candidate_count
        and charts_missing == 0
        and charts_failed == 0
        and pdf.get("pdf_exists") is True
        and pdf_cards == candidate_count
        and pdf.get("rtl_shaping") is True
    )
    status = "success" if report_complete else ("partial" if pdf.get("pdf_exists") else "failed")
    result = {
        "status": status,
        "report_complete": report_complete,
        "source_scan_summary": str(summary_path),
        "candidate_count": candidate_count,
        "histories_recovered": histories_recovered,
        "history_coverage_pct": round(100.0 * histories_recovered / candidate_count, 2) if candidate_count else 0.0,
        "charts_expected": charts_expected,
        "charts_generated": charts_generated,
        "charts_validated": charts_validated,
        "charts_missing": charts_missing,
        "charts_failed": charts_failed,
        "pdf_candidate_cards": pdf_cards,
        "pdf_rtl_shaping": bool(pdf.get("rtl_shaping")),
        "history_errors": errors,
        "investor_pack": pack,
        "pdf_report": pdf,
    }
    (root / "investor_report_job.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    if result["status"] != "success":
        raise RuntimeError(
            "Investor report is incomplete "
            f"(status={result['status']}, histories={histories_recovered}/{candidate_count}, "
            f"charts_validated={charts_validated}/{candidate_count}, "
            f"pdf_cards={pdf_cards}/{candidate_count}, rtl_shaping={pdf.get('rtl_shaping')}); "
            "partial artifacts were retained for diagnosis in investor_report_job.json"
        )
    print("INVESTOR_REPORT_JOB_RESULT=" + json.dumps({
        "status": result["status"],
        "candidate_count": len(candidates),
        "histories_recovered": len(history_cache),
        "history_errors": len(errors),
        "pdf_size_bytes": pdf.get("pdf_size_bytes", 0),
    }, ensure_ascii=False), flush=True)
    return result


if __name__ == "__main__":
    generate_report()
