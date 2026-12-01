"""Investor-facing technical report and multi-horizon chart pack.

Scores and wave labels are transparent diagnostics, not calibrated probabilities.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd


HORIZON_SPECS = [
    ("1w", "W-FRI", 5, 5), ("1m", "D", 20, 20), ("3m", "D", 60, 60),
    ("6m", "D", 120, 120), ("1y", "D", 240, 240),
    ("3y", "W-FRI", 120, 156), ("5y", "W-FRI", 200, 260),
    ("10y", "ME", 100, 120), ("15y", "ME", 150, 180),
    ("20y", "ME", 200, 240),
]


def _obj(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            result = json.loads(value)
            return result if isinstance(result, dict) else {}
        except Exception:
            return {}
    return {}


def _fmt(value, digits=1):
    try:
        x = float(value)
        return f"{x:,.{digits}f}" if math.isfinite(x) else "ناموجود"
    except (TypeError, ValueError):
        return "ناموجود"


def _horizon_score(frame: pd.DataFrame) -> dict:
    close = pd.to_numeric(frame.get("close"), errors="coerce").dropna()
    close = close[close > 0]
    if len(close) < 5:
        return {"status": "insufficient_history", "score": None, "bars": int(len(close))}
    last = float(close.iloc[-1])
    points, available = 0.0, 0
    checks = []
    if len(close) <= 5:
        rules = ((2, 25), (3, 25), (5, 25))
        momentum_lookback, momentum_weight = 3, 25
    else:
        rules = ((5, 15), (10, 15), (20, 25), (50, 20), (100, 15), (200, 10))
        momentum_lookback, momentum_weight = 15, 10
    for period, weight in rules:
        if len(close) >= period:
            avg = float(close.rolling(period).mean().iloc[-1])
            points += weight * (1.0 if last > avg else 0.0)
            available += weight
            checks.append({"rule": f"close_above_sma{period}", "pass": last > avg})
    ret = float(close.iloc[-1] / close.iloc[-min(momentum_lookback, len(close))] - 1)
    points += momentum_weight * (1.0 if ret > 0 else 0.0)
    available += momentum_weight
    checks.append({"rule": f"positive_{momentum_lookback-1}_bar_momentum", "pass": ret > 0})
    score = 100.0 * points / available if available else None
    return {
        "status": "diagnostic",
        "score": round(score, 1) if score is not None else None,
        "bars": int(len(close)),
        "last_close": round(last, 4),
        "return_14_bars_pct": round(ret * 100, 2) if len(close) >= 15 else None,
        "checks": checks,
        "method": "timeframe-specific close_vs_SMA_5_10_20_50_100_200_plus_14bar_momentum; not calibrated",
    }


def _resample(history: pd.DataFrame, rule: str) -> pd.DataFrame:
    frame = history.copy()
    if "date" in frame.columns:
        date_values = pd.to_numeric(frame["date"], errors="coerce")
        dates = pd.to_datetime(date_values.round().astype("Int64").astype(str), format="%Y%m%d", errors="coerce")
        frame = frame.assign(_date=dates).dropna(subset=["_date"]).set_index("_date")
    elif not isinstance(frame.index, pd.DatetimeIndex):
        return pd.DataFrame()
    for col in ("open", "high", "low", "close", "volume"):
        if col not in frame:
            frame[col] = np.nan
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    out = frame.resample(rule).agg({
        "open": "first", "high": "max", "low": "min",
        "close": "last", "volume": "sum",
    }).dropna(subset=["close"])
    out = out.reset_index()
    out = out.rename(columns={out.columns[0]: "date"})
    return out


def _score_horizons(history: pd.DataFrame) -> list[dict]:
    rows = []
    if history is None or history.empty:
        return [{"horizon": label, "status": "no_history", "score": None} for label, _, _, _ in HORIZON_SPECS]
    for label, rule, minimum, window in HORIZON_SPECS:
        sampled = history.copy() if rule == "D" else _resample(history, rule)
        sampled = sampled.tail(window)
        if len(sampled) < minimum:
            rows.append({"horizon": label, "status": "insufficient_history", "score": None, "bars": len(sampled)})
        else:
            rows.append({"horizon": label, **_horizon_score(sampled)})
    return rows


def _draw_candles(ax, frame: pd.DataFrame, title: str, max_bars: int = 180):
    data = frame.tail(max_bars).reset_index(drop=True)
    if data.empty:
        ax.set_title(title + " | داده کافی نیست")
        return
    for i, row in data.iterrows():
        o, h, l, c = [float(row[k]) for k in ("open", "high", "low", "close")]
        ax.vlines(i, l, h, linewidth=0.7)
        bottom, height = min(o, c), max(abs(c-o), max(abs(c), 1.0)*0.0005)
        ax.add_patch(__import__("matplotlib").patches.Rectangle(
            (i-0.28, bottom), 0.56, height, fill=(c >= o), alpha=0.65, linewidth=0.45
        ))
    close = data["close"].astype(float)
    if len(close) >= 20:
        ax.plot(np.arange(len(close)), close.rolling(20).mean(), linewidth=0.9, label="SMA20")
    if len(close) >= 50:
        ax.plot(np.arange(len(close)), close.rolling(50).mean(), linewidth=0.9, label="SMA50")
    if "date" in data.columns and len(data):
        positions = np.linspace(0, len(data)-1, min(6, len(data)), dtype=int)
        labels = []
        for pos in positions:
            value = data.iloc[pos]["date"]
            try:
                if isinstance(value, (int, float, np.integer, np.floating)) or str(value).isdigit():
                    labels.append(pd.to_datetime(str(int(value)), format="%Y%m%d").strftime("%Y-%m"))
                else:
                    labels.append(pd.to_datetime(value).strftime("%Y-%m"))
            except Exception:
                labels.append(str(value)[:10])
        ax.set_xticks(positions)
        ax.set_xticklabels(labels, rotation=25, ha="right", fontsize=7)
    ax.set_title(title, fontsize=9)
    ax.grid(True, alpha=0.2)
    ax.legend(loc="upper left", fontsize=7)


def _render_dashboard(history: pd.DataFrame, candidate: dict, path: Path, horizon_rows: list[dict]):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    # Make the Rectangle class available to the helper without relying on pyplot internals.
    import matplotlib.patches
    close = pd.to_numeric(history.get("close"), errors="coerce").dropna()
    if close.empty:
        raise ValueError("No valid close history")
    daily = history.copy()
    weekly = _resample(history, "W-FRI")
    monthly = _resample(history, "ME")
    fig, axes = plt.subplots(2, 2, figsize=(16, 11), constrained_layout=True)
    _draw_candles(axes[0, 0], daily.tail(60), "Short term | 60 daily sessions", 60)
    _draw_candles(axes[0, 1], daily.tail(252), "Medium term | 252 daily sessions", 180)
    _draw_candles(axes[1, 0], weekly.tail(260), "Long term | weekly candles", 180)
    _draw_candles(axes[1, 1], monthly.tail(240), "Long term | monthly candles", 180)

    plan = _obj(candidate.get("trade_plan"))
    levels = [
        ("Entry/retest", plan.get("breakout_retest_zone_low"), plan.get("breakout_retest_zone_high")),
        ("Stop loss", plan.get("breakout_stop_loss"), plan.get("breakout_stop_loss")),
        ("Target 1", plan.get("breakout_target_1_zone_low"), plan.get("breakout_target_1_zone_high")),
        ("Target 2", plan.get("breakout_target_2_zone_low"), plan.get("breakout_target_2_zone_high")),
    ]
    ax = axes[0, 0]
    for label, low, high in levels:
        try:
            lo, hi = float(low), float(high)
            if math.isfinite(lo) and math.isfinite(hi) and lo > 0 and hi > 0:
                ax.axhspan(lo, hi, alpha=0.07, label=label)
        except (TypeError, ValueError):
            continue
    # Explicit three-scenario decision map on the short-term panel.
    scenario_lines = [
        ("Bull: target 2", plan.get("breakout_target_2_zone_high"), "--"),
        ("Base: entry midpoint", (
            (float(plan.get("breakout_retest_zone_low")) + float(plan.get("breakout_retest_zone_high"))) / 2
            if plan.get("breakout_retest_zone_low") is not None and plan.get("breakout_retest_zone_high") is not None else None
        ), "-."),
        ("Bear: invalidation", plan.get("breakout_stop_loss"), ":"),
    ]
    for label, value, style in scenario_lines:
        try:
            level = float(value)
            if math.isfinite(level) and level > 0:
                ax.axhline(level, linestyle=style, linewidth=1.1, label=label)
        except (TypeError, ValueError):
            continue
    ax.legend(loc="best", fontsize=6, ncol=2)

    symbol = str(candidate.get("symbol", ""))
    score = candidate.get("score")
    fig.suptitle(f"Technical dashboard | Close {_fmt(close.iloc[-1], 0)} | Score {_fmt(score)} / 100", fontsize=14)
    fig.text(0.5, 0.005, "Long-term corporate-action adjustment has not been independently verified; long history is diagnostic only.", ha="center", fontsize=8)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def _paragraph(candidate: dict, horizon_rows: list[dict]) -> str:
    symbol = str(candidate.get("symbol", ""))
    patterns = _obj(candidate.get("price_patterns"))
    pa = _obj(candidate.get("price_action"))
    fib = _obj(candidate.get("fibonacci"))
    flow = _obj(candidate.get("money_flow"))
    fundamental = _obj(candidate.get("fundamental_analysis"))
    plan = _obj(candidate.get("trade_plan"))
    elliott = patterns.get("elliott") or []
    classical = patterns.get("classical") or []
    structure = (pa.get("market_structure") or {})
    events = structure.get("events") or []
    family_scores = _obj(candidate.get("family_scores"))
    family_text = "، ".join(f"{name}={_fmt((value or {}).get('score'))}" for name, value in family_scores.items()) or "جزئیات خانواده امتیاز در دسترس نیست"
    history_horizons = _obj(candidate.get("history_horizons"))
    adjustment_status = history_horizons.get("adjustment_status", "not_verified")
    elliott_diag = patterns.get("elliott_diagnostics") or {}
    integrity = _obj(candidate.get("data_integrity"))
    confirmed = [x for x in classical if x.get("status") == "confirmed"]
    active_elliott = [x for x in elliott if x.get("status") in {"forming", "confirmed_candidate", "completed_unconfirmed"}]
    fib_levels = fib.get("retracements") or []
    fib_text = "، ".join(f"{_fmt(x.get('ratio')*100,1)}٪: {_fmt(x.get('level'),0)}" for x in fib_levels[:3]) or "همگرایی معتبر ثبت نشده"
    horizon_text = "؛ ".join(
        f"{x['horizon']}={_fmt(x.get('score'))}/۱۰۰" if x.get("score") is not None
        else f"{x['horizon']}=داده ناکافی"
        for x in horizon_rows
    )
    if active_elliott:
        wave_text = "؛ ".join(
            f"{x.get('name')} ({x.get('status')}, اطمینان الگوریتمی {int(float(x.get('confidence',0))*100)}٪، ماشه {_fmt(x.get('trigger'),0)}، ابطال {_fmt(x.get('invalidation'),0)})"
            for x in active_elliott
        )
    else:
        wave_text = "در آخرین سوینگ‌ها شمارش موج ایمپالس معتبر شناسایی نشده؛ بنابراین موج ۱ تا ۵ یا اصلاح A-B-C به‌صورت قطعی نسبت داده نمی‌شود"
    classical_text = "، ".join(f"{x.get('name')} ({x.get('status')})" for x in classical) or "الگوی کلاسیک معتبر ثبت نشده"
    pa_text = "، ".join(x.get("name", "") for x in events) or structure.get("trend", "نامشخص")
    fundamentals_text = (
        f"امتیاز بنیادی {_fmt(fundamental.get('score'),0)}، وضعیت {fundamental.get('status')}"
        if fundamental else "تحلیل بنیادی/کدال در این اجرا اعمال نشده"
    )
    trade_text = (
        f"شکست: ماشه {_fmt(plan.get('breakout_trigger'),0)}؛ بازآزمایی {_fmt(plan.get('breakout_retest_zone_low'),0)} تا {_fmt(plan.get('breakout_retest_zone_high'),0)}؛ "
        f"حد ضرر {_fmt(plan.get('breakout_stop_loss'),0)}؛ اهداف {_fmt(plan.get('breakout_target_1_zone_low'),0)}–{_fmt(plan.get('breakout_target_1_zone_high'),0)} و "
        f"{_fmt(plan.get('breakout_target_2_zone_low'),0)}–{_fmt(plan.get('breakout_target_2_zone_high'),0)}؛ "
        f"RR هدف۱ {_fmt(plan.get('breakout_reward_risk_target_1'),2)} و هدف۲ {_fmt(plan.get('breakout_reward_risk_target_2'),2)}؛ وضعیت پولبک {plan.get('pullback_entry_status','نامشخص')}؛ حمایت ۲۰جلسه‌ای {_fmt(plan.get('support_20'),0)} و مقاومت ۲۰جلسه‌ای {_fmt(plan.get('resistance_20'),0)}؛ ATR14 {_fmt(plan.get('atr_14'),1)}؛ حجم مجاز با ریسک یک‌درصدی = سرمایه×۰٫۰۱ تقسیم بر فاصله ورود تا حد ضرر"
    ) if plan else "برنامه معامله معتبر موجود نیست؛ ورود ممنوع تا محاسبه و تأیید مجدد"
    return (
        f"**{symbol}** با قیمت پایانی {_fmt(candidate.get('close'),0)}، امتیاز تکنیکال **{_fmt(candidate.get('score'))}/۱۰۰** "
        f"(رتبه {candidate.get('rank','—')}) و امتیاز کیفیت سیگنال {_fmt(candidate.get('signal_quality_score'))} از ۱۰۰ "
        f"(غیرکالیبره و نه احتمال موفقیت) ارزیابی شده است. ساختار پرایس‌اکشن {structure.get('trend','نامشخص')} است؛ "
        f"رویدادها: {pa_text}. الگوهای کلاسیک: {classical_text}. موج‌شماری الیوت: {wave_text}؛ وضعیت ممیزی الیوت {elliott_diag.get('status','not_reported')}. "
        f"سطوح فیبوناچی اصلاحی: {fib_text}. اجزای امتیاز تکنیکال (روند/مومنتوم/مشارکت/قدرت روند): {family_text}. " +
        f"امتیاز ترکیبی {_fmt(candidate.get('composite_score'))} با پوشش {_fmt(candidate.get('composite_coverage_pct'))}٪. " +
        f"امتیازهای تشخیصی تایم‌فریم: {horizon_text}. وضعیت تعدیل تاریخچه: {adjustment_status}. "
        f"{trade_text}. سناریوی صعودی: تثبیت بالای ماشه و پولبک موفق تا هدف‌ها؛ سناریوی پایه: انتظار برای ورود در محدوده بازآزمایی و عدم تعقیب قیمت؛ سناریوی نزولی: شکست حد ابطال و خروج. " +
        f"{fundamentals_text}. وضعیت جریان پول: {flow.get('status','در دسترس نیست')}. "
        f"سلامت داده: ممیزی حجم {candidate.get('volume_audit_status','نامشخص')}. " +
        f"این گزارش در نسخه فعلی تحلیل بنیادی/کدال، تفکیک معاملات بلوکی و تطبیق معاملات ابطالی را اجرا نمی‌کند؛ این موارد عمداً به توسعه بعدی موکول شده‌اند. سطوح معاملاتی نیز مشروط‌اند و پیش از سفارش باید نقدشوندگی و وضعیت جاری نماد دوباره بررسی شود."
    )


def generate_investor_pack(scored: pd.DataFrame, history_cache: dict, report_dir: str | Path) -> dict:
    """Write an investor-facing Markdown, JSON, CSV and one clear chart per top candidate."""
    root = Path(report_dir)
    root.mkdir(parents=True, exist_ok=True)
    candidates = scored.head(20).to_dict("records") if scored is not None else []
    score_rows, trade_rows, paragraphs, charts, errors = [], [], [], [], []
    for position, candidate in enumerate(candidates, start=1):
        candidate = dict(candidate)
        current_rank = candidate.get("rank")
        if current_rank is None or pd.isna(current_rank):
            candidate["rank"] = position
        symbol = str(candidate.get("symbol", ""))
        code = str(candidate.get("ins_code", "")).strip()
        history = history_cache.get(code)
        horizon_rows = _score_horizons(history) if isinstance(history, pd.DataFrame) else [
            {"horizon": label, "status": "no_history", "score": None} for label, _, _, _ in HORIZON_SPECS
        ]
        for row in horizon_rows:
            score_rows.append({"symbol": symbol, "ins_code": code, **row})
        paragraphs.append(_paragraph(candidate, horizon_rows))
        plan = _obj(candidate.get("trade_plan"))
        trade_rows.append({
            "rank": candidate.get("rank"), "symbol": symbol, "close": candidate.get("close"),
            "technical_score": candidate.get("score"), "signal_quality_score": candidate.get("signal_quality_score"),
            "entry_low": plan.get("breakout_retest_zone_low"), "entry_high": plan.get("breakout_retest_zone_high"),
            "breakout_trigger": plan.get("breakout_trigger"), "stop_loss": plan.get("breakout_stop_loss"),
            "target1_low": plan.get("breakout_target_1_zone_low"), "target1_high": plan.get("breakout_target_1_zone_high"),
            "target2_low": plan.get("breakout_target_2_zone_low"), "target2_high": plan.get("breakout_target_2_zone_high"),
            "rr_target1": plan.get("breakout_reward_risk_target_1"), "rr_target2": plan.get("breakout_reward_risk_target_2"),
            "support20": plan.get("support_20"), "resistance20": plan.get("resistance_20"),
            "atr14": plan.get("atr_14"), "entry_status": plan.get("pullback_entry_status"),
            "risk_budget_formula": "capital * 0.01 / (entry_price - stop_loss)",
            "volume_audit_status": candidate.get("volume_audit_status"),
         })
        if isinstance(history, pd.DataFrame) and not history.empty:
            chart_path = root / "investor_charts" / f"{code}.png"
            try:
                _render_dashboard(history, candidate, chart_path, horizon_rows)
                charts.append({"symbol": symbol, "path": str(chart_path.relative_to(root))})
            except Exception as exc:
                errors.append({"symbol": symbol, "error": f"{type(exc).__name__}: {exc}"})
    pd.DataFrame(score_rows).to_csv(root / "investor_multi_horizon_scores.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(trade_rows).to_csv(root / "investor_trade_plans.csv", index=False, encoding="utf-8-sig")
    (root / "investor_stock_paragraphs.md").write_text(
        "# گزارش تحلیلی نمادهای منتخب بورس تهران\n\n"
        "تاریخ داده مطابق آخرین تاریخ هر نماد در خروجی اسکنر است. امتیازهای افق‌ها تشخیصی‌اند و احتمال موفقیت نیستند.\n\n"
        + ( "\n\n---\n\n" ).join(paragraphs),
        encoding="utf-8",
    )
    payload = {
        "candidate_count": len(candidates),
        "horizon_labels": [x[0] for x in HORIZON_SPECS],
        "paragraphs": paragraphs,
        "charts": charts,
        "chart_errors": errors,
        "scoring_note": "Horizon scores are a transparent moving-average/momentum diagnostic on resampled bars; not the calibrated 100-point daily technical score.",
        "elliott_note": "No Elliott count is forced; absent valid count is reported explicitly.",
        "limitations": [
            "Corporate-action adjustment remains unverified for long historical comparisons.",
            "Fundamental and Codal analysis is intentionally deferred to a later development phase.",
            "Block-trade assessment and canceled-trade reconciliation are intentionally deferred to a later development phase and are not executed in this version.",
            "Risk/reward references are conditional and not executable orders until entry confirmation.",
        ],
    }
    (root / "investor_report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return {
        "candidate_count": len(candidates),
        "paragraphs_file": str(root / "investor_stock_paragraphs.md"),
        "horizon_scores_file": str(root / "investor_multi_horizon_scores.csv"),
        "trade_plans_file": str(root / "investor_trade_plans.csv"),
        "json_file": str(root / "investor_report.json"),
        "charts_generated": len(charts),
        "charts_failed": len(errors),
        "chart_errors": errors,
    }
