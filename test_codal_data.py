import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from data.codal_data import (
    parse_search_payload, normalize_filing, search_company_filings,
)


class CodalParsingTests(unittest.TestCase):
    def test_json_payload(self):
        rows = parse_search_payload({"Letters": [{"Title": "گزارش فعالیت ماهانه"}]})
        self.assertEqual(len(rows), 1)

    def test_xml_payload(self):
        xml = """<ArrayOfCodalLetterHeaderDto><CodalLetterHeaderDto>
        <TracingNo>123</TracingNo><Title>گزارش فعالیت ماهانه</Title>
        <Symbol>فولاد</Symbol></CodalLetterHeaderDto></ArrayOfCodalLetterHeaderDto>"""
        rows = parse_search_payload(xml)
        self.assertEqual(rows[0]["TracingNo"], "123")

    def test_monthly_normalization(self):
        row = normalize_filing({
            "TracingNo": 123, "Title": "گزارش فعالیت ماهانه دوره ۱ ماهه منتهی به 1405/07/30",
            "Symbol": "فولاد", "PublishDateTime": "1405/08/06 16:00",
            "HasExcel": True, "IsEstimate": False,
        })
        self.assertEqual(row["kind"], "monthly_activity")
        self.assertEqual(row["period_end"], "1405/07/30")
        self.assertTrue(row["has_excel"])


    def test_rate_limit_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            session = Mock()
            response = Mock()
            response.status_code = 429
            session.get.return_value = response
            result = search_company_filings(
                "فولاد", session=session, cache_path=cache, now=1000, use_cache=False
            )
            self.assertEqual(result["status"], "rate_limited")
            self.assertFalse(cache.exists())

    def test_cache_avoids_second_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            session = Mock()
            response = Mock()
            response.status_code = 200
            response.json.return_value = {"Letters": [{
                "TracingNo": 9, "Title": "گزارش فعالیت ماهانه منتهی به 1405/07/30",
                "Symbol": "فولاد", "PublishDateTime": "1405/08/06",
            }]}
            session.get.return_value = response
            first = search_company_filings(
                "فولاد", session=session, cache_path=cache, now=1000, use_cache=False
            )
            second = search_company_filings(
                "فولاد", session=session, cache_path=cache, now=1001, use_cache=True
            )
            self.assertEqual(first["status"], "available")
            self.assertTrue(second["cache_hit"])
            self.assertEqual(session.get.call_count, 1)


if __name__ == "__main__":
    unittest.main()
