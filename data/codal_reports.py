"""Conservative extraction of tabular values from Codal Excel attachments.

The parser preserves raw labels, values and units. It does not infer a currency
scale or calculate growth unless period and unit metadata are independently
verified by a later validation layer.
"""
from __future__ import annotations

from io import BytesIO
from urllib.parse import urljoin, urlparse
import re
import zipfile

import pandas as pd
import requests

ALLOWED_HOSTS = {"codal.ir", "www.codal.ir"}
MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024

FIELD_TERMS = {
    "product": ("نام محصول", "شرح محصول", "نام کالا", "محصول", "product", "item"),
    "production_quantity": ("مقدار تولید", "تولید", "production quantity", "production"),
    "sales_quantity": ("مقدار فروش", "فروش مقداری", "تعداد فروش", "sales quantity", "quantity sold"),
    "sales_rate": ("نرخ فروش", "میانگین نرخ", "نرخ", "sales rate", "unit price"),
    "sales_amount": ("مبلغ فروش", "فروش ریالی", "مبلغ", "sales amount", "revenue"),
    "period": ("دوره", "ماه", "سال", "period", "month"),
}
PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def normalize_label(value) -> str:
    text = str(value or "").strip().lower().translate(PERSIAN_DIGITS)
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = re.sub(r"[\u200c\s]+", " ", text)
    return text


def classify_header(value) -> str | None:
    label = normalize_label(value)
    if not label or label in {"none", "nan"}:
        return None
    for field, terms in FIELD_TERMS.items():
        if any(normalize_label(term) in label for term in terms):
            return field
    return None


def parse_numeric(value):
    """Parse a numeric cell without guessing its unit or scale."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().translate(PERSIAN_DIGITS)
    if not text or text in {"-", "—", "نامشخص"}:
        return None
    text = text.replace(",", "").replace("٬", "").replace("٫", ".")
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").replace(" ", "")
    try:
        number = float(text)
        return -number if negative else number
    except ValueError:
        return None


def parse_excel_report(content: bytes, *, source_url: str = "") -> dict:
    """Extract candidate product rows from Codal xlsx/xlsm data.

    Header rows are detected heuristically. Original sheet/row/header labels
    are retained so callers can review and reconcile each extracted value.
    """
    if not isinstance(content, (bytes, bytearray)) or not content:
        return {"status": "empty_attachment", "source_url": source_url, "tables": []}
    if not zipfile.is_zipfile(BytesIO(content)):
        return {"status": "unsupported_or_invalid_excel", "source_url": source_url, "tables": []}
    try:
        workbook = pd.ExcelFile(BytesIO(content), engine="openpyxl")
    except Exception as exc:
        return {"status": "parse_error", "error": f"{type(exc).__name__}: {exc}", "source_url": source_url, "tables": []}

    tables = []
    for sheet_name in workbook.sheet_names:
        try:
            frame = pd.read_excel(workbook, sheet_name=sheet_name, header=None, dtype=object)
        except Exception:
            continue
        if frame.empty:
            continue
        header_candidates = []
        for row_index in range(min(len(frame), 40)):
            mapping = {}
            for column_index, value in enumerate(frame.iloc[row_index].tolist()):
                field = classify_header(value)
                if field and field not in mapping:
                    mapping[field] = column_index
            if len(mapping) >= 2:
                header_candidates.append((len(mapping), row_index, mapping))
        if not header_candidates:
            continue
        _, header_row, mapping = max(header_candidates, key=lambda x: (x[0], -x[1]))
        header_labels = {
            field: str(frame.iat[header_row, column] or "")
            for field, column in mapping.items()
        }
        rows = []
        for row_index in range(header_row + 1, len(frame)):
            raw_cells = frame.iloc[row_index].tolist()
            if all(pd.isna(value) or str(value).strip() == "" for value in raw_cells):
                continue
            product_value = raw_cells[mapping["product"]] if "product" in mapping else None
            if product_value is None or pd.isna(product_value) or not str(product_value).strip():
                # Do not silently interpret subtotal/footnote lines as products.
                continue
            item = {
                "source_sheet": str(sheet_name),
                "source_row": int(row_index + 1),
                "product": str(product_value).strip(),
                "raw_values": {},
                "numeric_values": {},
                "header_labels": header_labels,
            }
            for field, column in mapping.items():
                value = raw_cells[column] if column < len(raw_cells) else None
                item["raw_values"][field] = None if pd.isna(value) else str(value).strip()
                if field != "product":
                    item["numeric_values"][field] = parse_numeric(value)
            rows.append(item)
        if rows:
            tables.append({
                "sheet": str(sheet_name),
                "header_row": int(header_row + 1),
                "fields_detected": sorted(mapping),
                "rows": rows,
            })
    if not tables:
        return {
            "status": "no_recognized_tables",
            "source_url": source_url,
            "sheets_checked": workbook.sheet_names,
            "tables": [],
            "unit_status": "unverified",
        }
    return {
        "status": "parsed_candidate_tables",
        "source_url": source_url,
        "sheets_checked": workbook.sheet_names,
        "tables": tables,
        "unit_status": "unverified",
        "period_status": "unverified",
        "note": "Candidate rows only; confirm report period, units, totals and corrections before computing growth or fundamentals.",
    }


def download_codal_excel(url: str, *, session=None, timeout=(8, 25)) -> bytes:
    """Download a Codal Excel attachment from an explicitly allowed Codal host."""
    absolute = urljoin("https://www.codal.ir/", str(url or "").strip())
    parsed = urlparse(absolute)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError("Excel attachment URL must use HTTPS on codal.ir.")
    client = session or requests
    response = client.get(
        absolute,
        headers={"User-Agent": "Mozilla/5.0 (compatible; TehranStockScanner/1.0)"},
        timeout=timeout,
        stream=True,
    )
    response.raise_for_status()
    chunks = []
    total = 0
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if not chunk:
            continue
        total += len(chunk)
        if total > MAX_ATTACHMENT_BYTES:
            raise ValueError("Codal Excel attachment exceeds the 15 MB safety limit.")
        chunks.append(chunk)
    content = b"".join(chunks)
    if not zipfile.is_zipfile(BytesIO(content)):
        raise ValueError("Downloaded attachment is not a valid Excel workbook.")
    return content
