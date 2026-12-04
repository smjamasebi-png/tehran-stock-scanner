"""First-stage options monitor: data-quality report only, no trade signals yet."""
import json
from pathlib import Path
from .market_data import fetch_option_chain, filter_target_underlyings, is_market_session, summarize_pairs

def main() -> int:
    if not is_market_session():
        print("OPTIONS_MONITOR: outside configured Tehran session; skipped")
        return 0
    pairs, source = fetch_option_chain()
    selected = filter_target_underlyings(pairs)
    report = {"status": "feed_diagnostic_only", "source": source, "summary": summarize_pairs(pairs),
              "contracts": selected, "signals_enabled": False,
              "reason": "Pricing, strategy enumeration, probability calibration and execution checks are not yet validated."}
    out = Path("reports/options")
    out.mkdir(parents=True, exist_ok=True)
    path = out / "latest_chain_diagnostic.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OPTIONS_FEED_OK: raw={source['raw_rows']} parsed={source['parsed_pairs']} target_pairs={len(selected)}")
    print(f"OPTIONS_REPORT: {path}")
    return 0

if __name__ == "__main__": raise SystemExit(main())
