"""Automatic multi-horizon technical chart packs for ranked Tehran candidates.

Charts are descriptive scenario maps, not price guarantees or calibrated probabilities.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd


HORIZONS = (
    ("short_60_sessions", 60, 15),
    ("medium_120_sessions", 120, 30),
    ("long_252_sessions", 252, 60),
)


def calculate_channel_projection(history: pd.DataFrame, lookback: int, forecast_steps: int) -> dict:
    """Calculate log-linear regression channel and volatility-scaled scenarios."""
    if history is None or history.empty or "close" not in history:
        raise ValueError("A non-empty close-price history is required.")
    close = pd.to_numeric(history["close"], errors="coerce").dropna()
    close = close[close > 0].tail(int(lookback)).reset_index(drop=True)
    if len(close) < max(30, min(int(lookback), 60)):
        raise ValueError("Insufficient positive closing prices for channel calculation.")

    x = np.arange(len(close), dtype=float)
    log_price = np.log(close.to_numpy(dtype=float))
    slope, intercept = np.polyfit(x, log_price, 1)
    fitted = intercept + slope * x
    residual = log_price - fitted
    sigma = float(np.std(residual, ddof=1)) if len(residual) > 2 else 0.0
    sigma = max(sigma, 1e-6)

    future_x = np.arange(len(close), len(close) + int(forecast_steps) + 1, dtype=float)
    base_log = intercept + slope * future_x
    returns = np.diff(log_price)
    daily_vol = float(np.std(returns, ddof=1)) if len(returns) > 2 else sigma
    daily_vol = max(daily_vol, 1e-6)
    elapsed = np.sqrt(np.arange(len(future_x), dtype=float))
    scenario_width = daily_vol * elapsed
    base = np.exp(base_log)
    bull = np.exp(base_log + scenario_width)
    bear = np.exp(base_log - scenario_width)

    return {
        "close": close.to_numpy(dtype=float),
        "x": x,
        "regression": np.exp(fitted),
        "channel_upper": np.exp(fitted + 1.5 * sigma),
        "channel_lower": np.exp(fitted - 1.5 * sigma),
        "future_x": future_x,
        "base": base,
        "bull": bull,
        "bear": bear,
        "slope_pct_per_session": float((np.exp(slope) - 1.0) * 100),
        "daily_volatility_pct": float((np.exp(daily_vol) - 1.0) * 100),
        "channel_method": "log_linear_regression_plus_minus_1_5_residual_std",
        "projection_method": "slope_extrapolation_with_symmetric_sqrt_time_volatility_scenarios",
    }


def validate_png_file(path: str | Path, min_bytes: int = 1024) -> dict:
    """Verify that a rendered chart is a non-trivial PNG with valid dimensions."""
    target = Path(path)
    if not target.is_file():
        raise ValueError("chart_file_missing")
    size = target.stat().st_size
    if size < int(min_bytes):
        raise ValueError(f"chart_file_too_small:{size}")
    with target.open("rb") as handle:
        header = handle.read(8)
    if header != bytes([137, 80, 78, 71, 13, 10, 26, 10]):
        raise ValueError("invalid_png_signature")
    try:
        from PIL import Image
        with Image.open(target) as image:
            if image.format != "PNG":
                raise ValueError("invalid_png_format")
            width, height = image.size
            image.verify()
    except Exception as exc:
        raise ValueError(f"invalid_png_image:{type(exc).__name__}: {exc}") from exc
    if width < 100 or height < 100:
        raise ValueError(f"invalid_png_dimensions:{width}x{height}")
    return {"valid": True, "bytes": size, "width": width, "height": height}


def recover_missing_chart_histories(candidates: list[dict], history_by_code: dict,
                                    history_loader, max_attempts: int = 30) -> dict:
    """Refetch only final chart candidates omitted by the bounded indicator cache."""
    report = {"requested": 0, "attempted": 0, "recovered": 0,
              "recovered_codes": [], "unavailable": 0, "errors": []}
    missing = []
    seen = set()
    for candidate in candidates:
        code = str(candidate.get("ins_code", "")).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        current = history_by_code.get(code)
        if isinstance(current, pd.DataFrame) and not current.empty:
            continue
        missing.append((code, str(candidate.get("symbol", code))))
    report["requested"] = len(missing)
    for code, symbol in missing[:max(0, int(max_attempts))]:
        report["attempted"] += 1
        try:
            history = history_loader(code)
            if not isinstance(history, pd.DataFrame) or history.empty or "close" not in history:
                report["unavailable"] += 1
                report["errors"].append({"symbol": symbol, "ins_code": code,
                                         "reason": "history_unavailable_or_invalid"})
                continue
            close = pd.to_numeric(history["close"], errors="coerce")
            if int((close > 0).sum()) < 60:
                report["unavailable"] += 1
                report["errors"].append({"symbol": symbol, "ins_code": code,
                                         "reason": "fewer_than_60_valid_closes"})
                continue
            history_by_code[code] = history
            report["recovered"] += 1
            report["recovered_codes"].append(code)
        except Exception as exc:
            report["unavailable"] += 1
            report["errors"].append({"symbol": symbol, "ins_code": code,
                                     "reason": f"{type(exc).__name__}: {exc}"})
    for code, symbol in missing[max(0, int(max_attempts)):]:
        report["unavailable"] += 1
        report["errors"].append({"symbol": symbol, "ins_code": code,
                                 "reason": "recovery_attempt_limit_reached"})
    return report


def _safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value)).strip("._")
    return cleaned[:70] or "instrument"


def render_symbol_chart(history: pd.DataFrame, symbol: str, ins_code: str,
                        output_path: str | Path, trade_plan: dict | None = None) -> dict:
    """Render one PNG with short/medium/long channels and scenario paths."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    frame = history.copy()
    for col in ("close", "high", "low"):
        if col not in frame:
            frame[col] = pd.to_numeric(frame.get("close"), errors="coerce")
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame.dropna(subset=["close"]).query("close > 0").reset_index(drop=True)
    if len(frame) < 60:
        raise ValueError(f"{symbol}: fewer than 60 valid closes.")

    fig, axes = plt.subplots(3, 1, figsize=(14, 13), constrained_layout=True)
    summaries = []
    for ax, (label, lookback, forecast_steps) in zip(axes, HORIZONS):
        result = calculate_channel_projection(frame, lookback, forecast_steps)
        close = result["close"]
        x = result["x"]
        ax.plot(x, close, label="Actual close", linewidth=1.35)
        ax.plot(x, result["regression"], label="Regression midline", linewidth=1.0)
        ax.fill_between(x, result["channel_lower"], result["channel_upper"],
                        alpha=0.13, label="Regression channel ±1.5σ")

        # A separate rolling price channel based on recent highs/lows.
        segment = frame.tail(len(close)).reset_index(drop=True)
        high = pd.to_numeric(segment["high"], errors="coerce").fillna(segment["close"])
        low = pd.to_numeric(segment["low"], errors="coerce").fillna(segment["close"])
        upper = high.rolling(20, min_periods=5).max()
        lower = low.rolling(20, min_periods=5).min()
        ax.plot(x, upper, linestyle=":", linewidth=0.8, label="20-session swing channel")
        ax.plot(x, lower, linestyle=":", linewidth=0.8)

        fx = result["future_x"]
        ax.plot(fx, result["base"], linestyle="--", linewidth=1.4, label="Base path (trend extrapolation)")
        ax.plot(fx, result["bull"], linestyle="--", linewidth=1.0, label="Bull scenario")
        ax.plot(fx, result["bear"], linestyle="--", linewidth=1.0, label="Bear scenario")
        ax.fill_between(fx, result["bear"], result["bull"], alpha=0.10)

        if label == "short_60_sessions" and isinstance(trade_plan, dict):
            levels = (
                ("Entry ref", "entry_reference"),
                ("Stop", "stop_loss_reference"),
                ("Target 1", "target_1_2R"),
                ("Target 2", "target_2_3R"),
                ("Target 3", "target_3_4R"),
                ("Support 20", "support_20"),
                ("Resistance 20", "resistance_20"),
            )
            for level_label, key in levels:
                value = pd.to_numeric(pd.Series([trade_plan.get(key)]), errors="coerce").iloc[0]
                if pd.notna(value) and value > 0:
                    ax.axhline(float(value), linewidth=0.7, alpha=0.55, linestyle="-.",
                               label=f"{level_label}: {float(value):,.0f}")

        last_date = str(frame.iloc[-1].get("date", "latest"))
        ax.set_title(f"{label.replace('_', ' ').title()} | {lookback} sessions + {forecast_steps}-session scenarios")
        ax.set_ylabel("Price")
        ax.grid(True, alpha=0.2)
        ax.legend(loc="best", fontsize=7, ncol=2)
        ax.text(0.01, 0.02,
                f"Trend slope: {result['slope_pct_per_session']:.3f}%/session | "
                f"daily vol: {result['daily_volatility_pct']:.2f}% | last date: {last_date}",
                transform=ax.transAxes, fontsize=7)
        summaries.append({
            "horizon": label,
            "lookback_sessions": lookback,
            "forecast_sessions": forecast_steps,
            "slope_pct_per_session": round(result["slope_pct_per_session"], 5),
            "daily_volatility_pct": round(result["daily_volatility_pct"], 4),
            "base_terminal_price": round(float(result["base"][-1]), 4),
            "bull_terminal_price": round(float(result["bull"][-1]), 4),
            "bear_terminal_price": round(float(result["bear"][-1]), 4),
            "channel_method": result["channel_method"],
            "projection_method": result["projection_method"],
        })

    fig.suptitle(f"{symbol} ({ins_code}) — multi-horizon channel & scenario map", fontsize=14)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=135, bbox_inches="tight")
    plt.close(fig)
    file_validation = validate_png_file(output)
    return {
        "symbol": str(symbol),
        "ins_code": str(ins_code),
        "chart_file": str(output).replace("\\", "/"),
        "latest_close": float(frame["close"].iloc[-1]),
        "latest_date": str(frame.iloc[-1].get("date", "")),
        "trade_plan_included": isinstance(trade_plan, dict),
        "file_validation": file_validation,
        "horizons": summaries,
        "interpretation_warning": "Scenario paths are mechanical trend/volatility illustrations, not probabilities, forecasts with guaranteed accuracy, or trade instructions.",
    }


def generate_chart_pack(candidates: list[dict], history_by_code: dict[str, pd.DataFrame],
                        output_dir: str | Path, instrument_type: str,
                        progress_callback=None) -> dict:
    """Generate charts and manifest for a ranked set of stock or fund candidates."""
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    manifest = []
    errors = []
    total = len(candidates)
    for index, candidate in enumerate(candidates, start=1):
        code = str(candidate.get("ins_code", "")).strip()
        symbol = str(candidate.get("symbol", code)).strip() or code
        print(f"CHART_PROGRESS_START: {instrument_type} {index}/{total} {symbol}", flush=True)
        history = history_by_code.get(code)
        chart_status = "failed"
        chart_error = None
        if not code or history is None or history.empty:
            chart_error = "history_not_available_in_chart_cache"
            errors.append({"symbol": symbol, "ins_code": code, "error": chart_error})
        else:
            file_name = f"{_safe_name(symbol)}_{_safe_name(code)}.png"
            target = root / file_name
            try:
                rendered = render_symbol_chart(
                    history, symbol, code, target,
                    candidate.get("trade_plan") if instrument_type == "stock" else None,
                )
                manifest.append(rendered)
                chart_status = "generated_and_validated" if rendered.get("file_validation", {}).get("valid") else "generated_but_not_validated"
                if chart_status != "generated_and_validated":
                    chart_error = "png_validation_missing_or_failed"
                    errors.append({"symbol": symbol, "ins_code": code, "error": chart_error})
            except Exception as exc:
                chart_error = f"{type(exc).__name__}: {exc}"
                errors.append({"symbol": symbol, "ins_code": code, "error": chart_error})
        # Persist a partial manifest after each instrument so a timed-out
        # chart stage still leaves an auditable record of completed work.
        partial_manifest = {
            "instrument_type": instrument_type,
            "charts_generated": len(manifest),
            "charts_validated": sum(1 for row in manifest if row.get("file_validation", {}).get("valid")),
            "charts_failed": len(errors),
            "processed": index,
            "total": total,
            "charts": manifest,
            "errors": errors,
        }
        partial_path = root / "chart_manifest.json"
        partial_tmp = partial_path.with_suffix(".json.tmp")
        partial_tmp.write_text(json.dumps(partial_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        partial_tmp.replace(partial_path)
        if progress_callback is not None:
            try:
                progress_callback(instrument_type, index, total, symbol)
            except Exception:
                pass
        print(f"CHART_PROGRESS_END: {instrument_type} {index}/{total} {symbol} status={chart_status} error={chart_error or 'none'}", flush=True)

    manifest_path = root / "chart_manifest.json"
    manifest_path.write_text(json.dumps({
        "instrument_type": instrument_type,
        "charts_generated": len(manifest),
        "charts_validated": sum(1 for row in manifest if row.get("file_validation", {}).get("valid")),
        "charts_failed": len(errors),
        "charts": manifest,
        "errors": errors,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    pd.DataFrame([
        {"instrument_type": instrument_type, "symbol": row["symbol"],
         "ins_code": row["ins_code"], "chart_file": row["chart_file"],
         "latest_close": row["latest_close"], "latest_date": row["latest_date"]}
        for row in manifest
    ]).to_csv(root / "chart_manifest.csv", index=False, encoding="utf-8-sig")
    return {
        "instrument_type": instrument_type,
        "charts_generated": len(manifest),
        "charts_validated": sum(1 for row in manifest if row.get("file_validation", {}).get("valid")),
        "charts_failed": len(errors),
        "manifest_json": str(manifest_path).replace("\\", "/"),
        "manifest_csv": str(root / "chart_manifest.csv").replace("\\", "/"),
        "chart_directory": str(root).replace("\\", "/"),
        "charts": manifest,
        "errors": errors,
    }
