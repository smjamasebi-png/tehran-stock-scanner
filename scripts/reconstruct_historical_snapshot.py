"""Leakage-safe point-in-time technical snapshot from an offline OHLCV CSV.

Required columns: ins_code,symbol,date,open,high,low,close,volume.
Optional yVal restricts the input to ordinary shares (300). Prices must use a
single unit (normally rial). No network access or live-scanner changes occur.
"""
from __future__ import annotations
import argparse, json, sys
from datetime import datetime
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from data.indicators import calculate_indicators
from data.scoring import add_volume_average, score_latest_signal

REQUIRED = {"ins_code", "symbol", "date", "open", "high", "low", "close", "volume"}

def _valid_date(value):
    text = str(value).strip()
    if not text.isdigit() or len(text) != 8:
        return False
    try:
        datetime.strptime(text, "%Y%m%d")
        return True
    except ValueError:
        return False

def _safe(value):
    if isinstance(value, dict):
        return {str(k): _safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(v) for v in value]
    if hasattr(value, "item"):
        try:
            return _safe(value.item())
        except (ValueError, TypeError):
            pass
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value

def reconstruct_snapshot(input_path, as_of, output_dir, min_history=120):
    as_of = str(as_of).strip()
    if not _valid_date(as_of):
        raise ValueError("as_of must be a valid YYYYMMDD date")
    if not isinstance(min_history, int) or min_history < 60:
        raise ValueError("min_history must be >= 60")
    source = Path(input_path)
    if not source.is_file():
        raise FileNotFoundError(source)
    raw = pd.read_csv(source, dtype={"ins_code": "string", "symbol": "string", "date": "string"})
    missing = sorted(REQUIRED - set(raw.columns))
    if missing:
        raise ValueError(f"missing required columns: {missing}")
    for col in ("ins_code", "symbol", "date"):
        raw[col] = raw[col].astype("string").str.strip()
    if raw["ins_code"].isna().any() or (~raw["ins_code"].str.fullmatch(r"\d+")).any():
        raise ValueError("ins_code must contain digits only")
    if raw["symbol"].isna().any() or raw["symbol"].eq("").any():
        raise ValueError("symbol must be non-empty")
    bad_dates = ~raw["date"].map(_valid_date)
    if bad_dates.any():
        raise ValueError(f"{int(bad_dates.sum())} invalid date rows")
    numeric = ["open", "high", "low", "close", "volume"]
    for col in numeric:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")
    if "last" in raw.columns:
        raw["last"] = pd.to_numeric(raw["last"], errors="coerce")
    future_rows = int((raw["date"] > as_of).sum())
    data = raw.loc[raw["date"] <= as_of].copy()
    outdir = Path(output_dir)
    outdir.mkdir(parents=True, exist_ok=True)
    scored, rejected = [], []

    for code, group in data.groupby("ins_code", sort=True):
        group = group.sort_values("date", kind="mergesort").reset_index(drop=True)
        symbols = group["symbol"].dropna().unique().tolist()
        symbol = str(symbols[-1]) if symbols else str(code)
        if len(symbols) != 1:
            rejected.append({"ins_code": str(code), "symbol": symbol, "status": "identity_conflict"})
            continue
        if group["date"].duplicated().any():
            rejected.append({"ins_code": str(code), "symbol": symbol, "status": "duplicate_sessions"})
            continue
        if group.empty or str(group.iloc[-1]["date"]) != as_of:
            rejected.append({"ins_code": str(code), "symbol": symbol, "status": "missing_as_of_session",
                             "latest_available_date": str(group.iloc[-1]["date"]) if not group.empty else None})
            continue
        if len(group) < min_history:
            rejected.append({"ins_code": str(code), "symbol": symbol, "status": "insufficient_history",
                             "history_rows": int(len(group))})
            continue
        if group[numeric].isna().any().any():
            rejected.append({"ins_code": str(code), "symbol": symbol, "status": "invalid_ohlcv",
                             "reason": "missing/non-numeric OHLCV"})
            continue
        if (group[["open", "high", "low", "close"]] <= 0).any().any() or (group["volume"] < 0).any():
            rejected.append({"ins_code": str(code), "symbol": symbol, "status": "invalid_ohlcv",
                             "reason": "prices must be positive; volume non-negative"})
            continue
        bad_range = ((group["high"] < group[["open", "close", "low"]].max(axis=1)) |
                     (group["low"] > group[["open", "close", "high"]].min(axis=1)))
        if bad_range.any():
            rejected.append({"ins_code": str(code), "symbol": symbol, "status": "invalid_ohlc_range"})
            continue
        if "yVal" in group.columns:
            yvals = pd.to_numeric(group["yVal"], errors="coerce")
            if yvals.isna().any() or (yvals != 300).any():
                rejected.append({"ins_code": str(code), "symbol": symbol,
                                 "status": "not_common_stock_yval_300",
                                 "reason": "yVal must be present and equal 300 on every supplied session"})
                continue
        history = group.copy()
        history["date"] = pd.to_numeric(history["date"], errors="coerce")
        try:
            indicators = add_volume_average(calculate_indicators(history))
            score = score_latest_signal(indicators)
        except Exception as exc:
            rejected.append({"ins_code": str(code), "symbol": symbol,
                             "status": "indicator_error", "reason": f"{type(exc).__name__}: {exc}"})
            continue
        last = history.iloc[-1]
        scored.append({
            "ins_code": str(code), "symbol": symbol, "as_of_date": as_of,
            "history_rows": int(len(history)), "close": float(last["close"]),
            "volume": int(last["volume"]), "technical_score": score.get("score"),
            "signal_quality_score": score.get("signal_quality_score"),
            "signal_quality_calibration": "uncalibrated_not_probability",
            "rating": score.get("rating"), "ready": bool(score.get("ready")),
            "score_coverage_pct": score.get("score_coverage_pct"),
            "family_scores": json.dumps(_safe(score.get("family_scores", {})), ensure_ascii=False),
            "components": json.dumps(_safe(score.get("components", {})), ensure_ascii=False),
            "reasons": "؛ ".join(score.get("reasons", [])),
            "unavailable": "؛ ".join(score.get("unavailable", [])),
        })

    frame = pd.DataFrame(scored)
    if not frame.empty:
        frame["_sort_score"] = pd.to_numeric(frame["technical_score"], errors="coerce")
        eligible = frame["ready"] & frame["_sort_score"].notna()
        frame["rank"] = pd.NA
        frame.loc[eligible, "rank"] = frame.loc[eligible, "_sort_score"].rank(
            method="first", ascending=False).astype("Int64")
        frame = frame.sort_values(["ready", "_sort_score", "symbol"],
                                  ascending=[False, False, True], na_position="last")
        frame = frame.drop(columns=["_sort_score"])
    else:
        frame = pd.DataFrame(columns=["rank", "ins_code", "symbol", "as_of_date", "technical_score"])
    frame.to_csv(outdir / "historical_technical_ranking.csv", index=False, encoding="utf-8-sig")

    audit = {
        "status": "completed_with_results" if scored else "no_eligible_symbols",
        "as_of_date": as_of, "source_file": source.name,
        "input_rows": int(len(raw)), "rows_after_as_of_filter": int(len(data)),
        "future_rows_excluded": future_rows, "symbols_with_scores": len(scored),
        "rejected_symbols": len(rejected), "ready_symbols": int(sum(bool(x["ready"]) for x in scored)),
        "minimum_history_sessions": min_history,
        "universe_scope": "yVal_300_present" if "yVal" in raw.columns else "unverified_yVal_missing",
        "price_unit_assumption": "rial; verify the source export unit",
        "limitations": [
            "Point-in-time technical-score snapshot only; not a forward-return backtest.",
            "No live quote, liquidity/trade-status audit, chart-pattern review, entry/stop/target plan or investor PDF.",
            "Input source coverage, identity, completeness and licensing require independent verification.",
            "Corporate-action adjustment and block/canceled-volume reconciliation are not certified.",
            "Signal-quality score is heuristic and is not a probability of profit.",
        ],
        "rejected": rejected,
    }
    (outdir / "historical_snapshot_audit.json").write_text(
        json.dumps(_safe(audit), ensure_ascii=False, indent=2), encoding="utf-8")
    return audit

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="normalized OHLCV CSV")
    parser.add_argument("--as-of", required=True, help="YYYYMMDD, e.g. 20261221")
    parser.add_argument("--output-dir", default="reports/historical_snapshot")
    parser.add_argument("--min-history", type=int, default=120)
    args = parser.parse_args()
    audit = reconstruct_snapshot(args.input, args.as_of, args.output_dir, args.min_history)
    print(json.dumps(_safe(audit), ensure_ascii=False, indent=2))
    if audit["status"] != "completed_with_results":
        raise SystemExit(2)

if __name__ == "__main__":
    main()
