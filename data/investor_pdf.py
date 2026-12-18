"""Create a Persian, card-based PDF from the investor report artifacts."""
from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path


def _rtl(value):
    text = str(value if value is not None else "—")
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text))
    except ImportError:
        # Keep generation available; the caller records the font/shaping limitation.
        return text


_STATUS_FA = {
    "wait_for_deeper_pullback": "انتظار برای پولبک عمیق‌تر",
    "close_above_resistance_needs_retest": "عبور از مقاومت؛ نیازمند تثبیت و بازآزمایی",
    "unverified": "راستی‌آزمایی‌نشده",
    "not_requested": "درخواست‌نشده",
    "verified": "تأییدشده",
    "partial": "ناقص",
    "unavailable": "در دسترس نیست",
    "within_prior_resistance": "در محدوده مقاومت قبلی",
    "beyond_prior_resistance_requires_breakout_confirmation": "بالاتر از مقاومت قبلی؛ نیازمند تأیید شکست",
    "available": "در دسترس",
    "awaiting_verified_codal_statements": "در انتظار صورت‌های مالی تأییدشده کدال",
    "tsetmc_events_plus_reference_fallback_unverified": "رویدادهای تعدیل TSETMC به‌همراه مرجع جایگزین؛ تأییدنشده",
    "no_valid_recent_impulse_count": "موج ایمپالس معتبر اخیر شناسایی نشد",
    "aligned_bullish": "هم‌جهت صعودی",
    "bullish_bos": "شکست ساختار صعودی",
    "rising_wedge": "کنج صعودی",
    "invalidated": "ابطال‌شده",
    "insufficient_history": "تاریخچه ناکافی",
    "not_recorded": "ثبت‌نشده",
    "valid": "معتبر",
    "true": "بله",
    "false": "خیر",
    "wait": "انتظار",
    "buy": "خرید",
    "sell": "فروش",
}


def _display_status(value) -> str:
    """Translate known machine-readable status values for the Persian PDF."""
    if value is None or str(value).strip() == "":
        return "—"
    text = str(value).strip()
    return _STATUS_FA.get(text.lower(), text)


def _translate_status_tokens(value: str) -> str:
    """Translate known underscore-delimited status tokens in technical narrative."""
    text = str(value)
    for token in sorted(_STATUS_FA, key=len, reverse=True):
        if "_" not in token:
            continue
        text = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(token)}(?![A-Za-z0-9_])",
                      _STATUS_FA[token], text, flags=re.IGNORECASE)
    return text


def _signal_quality_label(row: dict) -> str:
    """Resolve the heuristic label even when the compact trade-plan CSV omits it."""
    labels = {
        "high_heuristic": "بالا*",
        "moderate_heuristic": "متوسط*",
        "low_heuristic": "پایین*",
    }
    supplied = str(row.get("signal_quality_label") or "").strip()
    if supplied in labels:
        return labels[supplied]

    try:
        score = float(row.get("signal_quality_score"))
    except (TypeError, ValueError):
        return "ناموجود"
    if not 0 <= score <= 100:
        return "ناموجود"
    if score >= 80:
        return labels["high_heuristic"]
    if score >= 65:
        return labels["moderate_heuristic"]
    return labels["low_heuristic"]



def _live_quote_rows(row: dict) -> list[tuple[str, str]]:
    """Render live quotes separately and warn when daily-derived plans are stale."""
    status = str(row.get("live_quote_status") or "not_recorded").strip().lower()
    if status != "valid":
        return [("قیمت زنده", f"معتبر/تأییدشده نیست (وضعیت {_display_status(status)})")]

    def number(value, digits=0):
        try:
            result = float(value)
            if not math.isfinite(result):
                return "ناموجود"
            return f"{result:,.{digits}f}"
        except (TypeError, ValueError, OverflowError):
            return "ناموجود"

    def date_text(value):
        try:
            digits = str(int(float(value)))
            if len(digits) == 8:
                return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"
        except (TypeError, ValueError, OverflowError):
            pass
        return str(value) if value not in (None, "") else "نامشخص"

    def time_text(value):
        try:
            digits = str(int(float(value))).zfill(6)
            if len(digits) == 6:
                return f"{digits[:2]}:{digits[2:4]}:{digits[4:]}"
        except (TypeError, ValueError, OverflowError):
            pass
        return "نامشخص"

    quote_date = row.get("live_quote_date")
    history_date = row.get("daily_history_date")
    rows = [
        ("آخرین معامله زنده", number(row.get("live_last"))),
        ("قیمت پایانی جاری (در حال تشکیل)", number(row.get("live_close"))),
        ("تاریخ/زمان قیمت زنده", f"{date_text(quote_date)} {time_text(row.get('live_quote_time'))}"),
    ]
    change = row.get("live_price_change_pct")
    try:
        change_value = float(change)
        if math.isfinite(change_value):
            rows.append(("تغییر آخرین معامله نسبت به پایانی روزانه", f"{change_value:+.2f}٪"))
    except (TypeError, ValueError, OverflowError):
        pass

    mode = str(row.get("live_quote_session_mode") or "")
    try:
        newer_quote = int(float(quote_date)) > int(float(history_date))
    except (TypeError, ValueError, OverflowError):
        newer_quote = False
    if row.get("plan_freshness_status") == "requires_recalculation" or (
        mode == "current_session_intraday" and newer_quote
    ):
        note = row.get("plan_freshness_note") or (
            f"سطوح معاملاتی بر اساس کندل کامل {date_text(history_date)} هستند و با قیمت زنده "
            f"{date_text(quote_date)} هم‌تاریخ نیستند؛ پیش از سفارش باید باز‌محاسبه شوند."
        )
        rows.append(("اعتبار سطوح ورود/حدضرر/اهداف", str(note)))
    else:
        rows.append((
            "مبنای سطوح معاملاتی",
            f"آخرین کندل روزانه کامل تا {date_text(history_date)}؛ قیمت جاری و نقدشوندگی پیش از سفارش دوباره بررسی شود.",
        ))
    return rows

def generate_investor_pdf(report_dir: str | Path) -> dict:
    """Build a mobile-readable PDF with one section/card per ranked stock."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT, TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
        Image, PageBreak, KeepTogether,
    )
    from xml.sax.saxutils import escape

    root = Path(report_dir)
    json_path = root / "investor_report.json"
    plans_path = root / "investor_trade_plans.csv"
    if not json_path.exists():
        raise FileNotFoundError("investor_report.json is required before PDF generation")
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    plans = {}
    if plans_path.exists():
        with plans_path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                plans[str(row.get("symbol", ""))] = row

    try:
        import arabic_reshaper  # noqa: F401
        from bidi.algorithm import get_display  # noqa: F401
        shaping_available = True
    except ImportError:
        shaping_available = False

    font_candidates = [
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"),
    ]
    font_path = next((p for p in font_candidates if p.exists()), None)
    if font_path:
        try:
            pdfmetrics.registerFont(TTFont("PersianSans", str(font_path)))
            font_name = "PersianSans"
        except Exception:
            font_name = "Helvetica"
    else:
        font_name = "Helvetica"

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PersianTitle", parent=styles["Title"], fontName=font_name,
        fontSize=17, leading=25, alignment=TA_RIGHT, textColor=colors.HexColor("#18384b"),
    )
    body_style = ParagraphStyle(
        "PersianBody", parent=styles["BodyText"], fontName=font_name,
        fontSize=8.5, leading=14, alignment=TA_RIGHT, spaceAfter=4,
    )
    small_style = ParagraphStyle(
        "PersianSmall", parent=body_style, fontSize=7.5, leading=11,
    )
    heading_style = ParagraphStyle(
        "PersianHeading", parent=styles["Heading2"], fontName=font_name,
        fontSize=12, leading=17, alignment=TA_RIGHT, textColor=colors.HexColor("#155477"),
    )
    governance = payload.get("score_governance") if isinstance(payload.get("score_governance"), dict) else {}
    entry_review_enabled = governance.get("entry_review_enabled") is True
    entry_review_text = (
        "فهرست بررسی ورود فعال است، اما همچنان تأیید انسانی و کنترل داده لازم است."
        if entry_review_enabled else
        "فهرست آماده بررسی ورود غیرفعال است؛ امتیازها فعلاً فقط تشخیصی و پژوهشی‌اند."
    )
    story = [
        Paragraph(_rtl("گزارش تحلیلی و کارت‌های معاملاتی بورس تهران"), title_style),
        Spacer(1, 4 * mm),
        Paragraph(_rtl(
            "این گزارش غربالگری تکنیکال است. امتیاز تکنیکال و کیفیت سیگنال احتمال سود نیستند. "
            "هیچ رتبه‌ای به‌تنهایی مجوز خرید نیست؛ " + entry_review_text +
            " داده قیمت زنده و ممیزی حجم باید پیش از تصمیم دوباره بررسی شوند."
        ), body_style),
        Spacer(1, 3 * mm),
    ]

    paragraphs = payload.get("paragraphs", [])
    charts = {str(x.get("symbol", "")): x for x in payload.get("charts", [])}
    for idx, text in enumerate(paragraphs, start=1):
        # The narrative already contains rank, symbol and detailed technical rationale.
        match = re.search(r"^\*\*(.+?)\*\*", str(text).strip())
        symbol = match.group(1).strip() if match else f"نماد رتبه {idx}"
        row = plans.get(symbol, {})
        story.append(Paragraph(_rtl(f"رتبه {idx} — {symbol}"), heading_style))
        if row:
            key_pairs = [
                ("قیمت پایانی آخرین روز کامل", f"{row.get('close') or '—'} (تاریخ {row.get('daily_history_date') or 'نامشخص'})"),
                *_live_quote_rows(row),
                ("امتیاز تکنیکال", row.get("technical_score")),
                ("پوشش واقعی مؤلفه‌های تکنیکال", f"{row.get('score_coverage_pct') if row.get('score_coverage_pct') not in (None, '') else '—'}٪ (حداقل {row.get('minimum_score_coverage_pct') if row.get('minimum_score_coverage_pct') not in (None, '') else '—'}٪)"),
                ("پوشش خانواده‌های اصلی", (
                    "کافی" if str(row.get("core_family_coverage_passed")).strip().lower() in {"true", "1"}
                    else "ناکافی" if str(row.get("core_family_coverage_passed")).strip().lower() in {"false", "0"}
                    else "ثبت‌نشده"
                )),
                ("کیفیت سیگنال (نه احتمال سود)", f"{row.get('signal_quality_score') if row.get('signal_quality_score') is not None else '—'} ({_signal_quality_label(row)})"),
                ("مجوز بررسی ورود", row.get("entry_review_status", "غیرفعال؛ اعتبارسنجی امتیازها تکمیل نشده است")),
                ("تصمیم ورود", _display_status(row.get("overall_entry_decision"))),
                ("خرید فوری", _display_status(row.get("buy_now"))),
                ("پولبک", _display_status(row.get("pullback_entry_status"))),
                ("وضعیت شکست", _display_status(row.get("breakout_status"))),
                ("ورود/بازآزمایی شکست", f"{row.get('entry_low') or '—'} تا {row.get('entry_high') or '—'}"),
                ("حد ضرر شکست", row.get("stop_loss")),
                ("اهداف شکست", f"{row.get('target1_low') or '—'} / {row.get('target2_low') or '—'} / {row.get('target3') or '—'}"),
                ("تفسیر اهداف", "سناریوهای ریسک به بازده؛ نه مقاومت ساختاری" if row.get("target_interpretation") == "risk_multiple_scenarios_not_structural_levels" else "نیازمند بررسی"),
                ("قابلیت اقدام اهداف قدیمی", "خیر" if str(row.get("legacy_targets_actionable")).lower() in {"false", "0"} else "تأییدنشده"),
                ("مقاومت ساختاری مرجع", row.get("structural_resistance_reference") or "—"),
                ("وضعیت هدف پولبک ۱", _display_status(row.get("pullback_target_1_structural_status"))),
                ("وضعیت هدف پولبک ۲", _display_status(row.get("pullback_target_2_structural_status"))),
                ("تأیید شکست برای اهداف شکست", "الزامی" if str(row.get("breakout_targets_require_confirmation")).lower() in {"true", "1"} else "ثبت‌نشده"),
                ("حمایت/مقاومت کوتاه‌مدت", f"{row.get('support20') or '—'} / {row.get('resistance20') or '—'}"),
                ("حمایت/مقاومت میان‌مدت", f"{row.get('support120') or '—'} / {row.get('resistance120') or '—'}"),
                ("ممیزی حجم", _display_status(row.get("volume_audit_status"))),
                ("ممیزی جلسات اخیر", f"{_display_status(row.get('historical_volume_audit_status', 'not_requested'))}؛ تطبیق {row.get('historical_volume_sessions_checked') or 0} از {row.get('historical_volume_sessions_requested') or 0} جلسه؛ ابطالی {row.get('historical_canceled_rows') or 0}؛ مغایرت {row.get('historical_volume_mismatch_sessions') or 0}"),
                ("ردیف ابطالی / نامعلوم", f"{row.get('canceled_rows') or '—'} / {row.get('unknown_status_rows') or '—'}"),
            ]
            data = [[Paragraph(_rtl(k), small_style), Paragraph(_rtl(v), small_style)] for k, v in key_pairs]
            table = Table(data, colWidths=[48 * mm, 112 * mm], hAlign="RIGHT")
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef3f6")),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d7e0e6")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            story.append(table)
            story.append(Spacer(1, 2 * mm))

        # Keep all narrative text; markdown syntax is removed without inventing facts.
        clean = str(text)
        clean = clean.replace("**", "").replace("__", "")
        clean = clean.replace("`", "")
        for para in [p.strip() for p in clean.splitlines() if p.strip() and not p.strip().startswith("#")]:
            story.append(Paragraph(_rtl(escape(_translate_status_tokens(para))), small_style))

        chart = charts.get(symbol)
        chart_path = root / chart["path"] if chart and chart.get("path") else None
        if chart_path is not None and chart_path.exists():
            try:
                img = Image(str(chart_path), width=160 * mm, height=92 * mm, kind="proportional")
                story.append(Spacer(1, 2 * mm))
                story.append(img)
            except Exception:
                story.append(Paragraph(
                    _rtl("نمودار این نماد در PDF قابل درج نبود؛ فایل PNG یا خطای آن در بسته گزارش ثبت شده است."),
                    small_style,
                ))
        else:
            story.append(Paragraph(
                _rtl("نمودار این نماد در این اجرا تولید نشده یا فایل آن موجود نیست؛ جزئیات در investor_report.json ثبت شده است."),
                small_style,
            ))
        if idx < len(paragraphs):
            story.append(PageBreak())

    output = root / "investor_mobile_report.pdf"
    doc = SimpleDocTemplate(
        str(output), pagesize=A4, rightMargin=15 * mm, leftMargin=15 * mm,
        topMargin=13 * mm, bottomMargin=13 * mm, title="Tehran Stock Investor Report",
        author="Tehran Stock Scanner",
    )
    doc.build(story)
    return {
        "pdf_file": str(output),
        "pdf_exists": output.exists(),
        "pdf_size_bytes": output.stat().st_size if output.exists() else 0,
        "candidate_cards": len(paragraphs),
        "font": font_name,
        "rtl_shaping": bool(font_path and font_name != "Helvetica" and shaping_available),
    }
