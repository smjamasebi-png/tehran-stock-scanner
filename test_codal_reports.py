import unittest
from io import BytesIO

import pandas as pd

from data.codal_reports import (
    classify_header, download_codal_excel, parse_excel_report, parse_numeric,
)


def make_workbook():
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        pd.DataFrame([
            ["گزارش فعالیت ماهانه"],
            ["نام محصول", "مقدار تولید", "مقدار فروش", "نرخ فروش", "مبلغ فروش"],
            ["محصول الف", "۱۲۰۰", "۱۰۰۰", "۲۵٬۰۰۰", "۲۵٬۰۰۰٬۰۰۰"],
            ["محصول ب", 500, 450, 30000, 13500000],
        ]).to_excel(writer, sheet_name="ماهانه", header=False, index=False)
    return output.getvalue()


class CodalReportExtractionTests(unittest.TestCase):
    def test_persian_header_classification(self):
        self.assertEqual(classify_header("مقدار تولید"), "production_quantity")
        self.assertEqual(classify_header("مبلغ فروش"), "sales_amount")

    def test_numeric_persian_digits_and_separators(self):
        self.assertEqual(parse_numeric("۲۵٬۰۰۰"), 25000.0)
        self.assertEqual(parse_numeric("(1,250.5)"), -1250.5)
        self.assertIsNone(parse_numeric("-"))

    def test_extracts_candidate_product_rows_and_preserves_units_as_unverified(self):
        result = parse_excel_report(make_workbook(), source_url="https://www.codal.ir/Reports/example.xlsx")
        self.assertEqual(result["status"], "parsed_candidate_tables")
        self.assertEqual(result["unit_status"], "unverified")
        self.assertEqual(len(result["tables"]), 1)
        rows = result["tables"][0]["rows"]
        self.assertEqual(rows[0]["product"], "محصول الف")
        self.assertEqual(rows[0]["numeric_values"]["sales_quantity"], 1000.0)
        self.assertEqual(rows[0]["numeric_values"]["sales_amount"], 25000000.0)

    def test_rejects_non_excel_attachment(self):
        result = parse_excel_report(b"not an excel file")
        self.assertEqual(result["status"], "unsupported_or_invalid_excel")

    def test_download_rejects_non_codal_host_before_request(self):
        with self.assertRaises(ValueError):
            download_codal_excel("https://example.com/report.xlsx")


if __name__ == "__main__":
    unittest.main()
