"""Options monitor: feed and defined-risk payoff candidates; no probability-qualified signals yet."""
import json
from pathlib import Path
from requests.exceptions import RequestException
from .market_data import fetch_option_chain, filter_target_underlyings, is_market_session, summarize_pairs
from .candidates import enumerate_defined_risk_candidates

def _write_report(report: dict) -> Path:
    out = Path("reports/options")
    out.mkdir(parents=True, exist_ok=True)
    path = out / "latest_chain_diagnostic.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path

def main() -> int:
    if not is_market_session():
        print("OPTIONS_MONITOR: outside configured Tehran session; skipped")
        return 0
    try:
        pairs, source = fetch_option_chain()
    except (RequestException, ValueError) as exc:
        report = {
            "status": "feed_unavailable",
            "signals_enabled": False,
            "contracts": [],
            "candidate_count": 0,
            "candidates": [],
            "error_type": type(exc).__name__,
            "reason": "TSETMC option-chain feed unavailable after bounded retries; no stale data or signals were used.",
        }
        path = _write_report(report)
        print(f"OPTIONS_FEED_UNAVAILABLE: {type(exc).__name__}: {exc}")
        print(f"OPTIONS_REPORT: {path}")
        return 0

    selected = filter_target_underlyings(pairs)
    candidates = enumerate_defined_risk_candidates(selected)
    report = {
        "status": "research_candidates_only", "source": source,
        "summary": summarize_pairs(pairs), "contracts": selected,
        "candidate_count": len(candidates), "candidates": candidates,
        "signals_enabled": False,
        "reason": "Probability calibration, fee/slippage model, quote freshness, depth units and broker execution checks are not yet validated.",
    }
    path = _write_report(report)
    print(f"OPTIONS_FEED_OK: raw={source['raw_rows']} parsed={source['parsed_pairs']} target_pairs={len(selected)} candidates={len(candidates)}")
    print(f"OPTIONS_REPORT: {path}")
    return 0

if __name__ == "__main__": raise SystemExit(main())
