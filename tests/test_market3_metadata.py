import unittest
import pandas as pd

from data.market3_metadata import enrich_market3_metadata


class Market3MetadataTests(unittest.TestCase):
    def test_exact_instrument_info_code_enriches_metadata(self):
        frame = pd.DataFrame([
            {"symbol": "نماد3", "ins_code": "123", "cgrValCotTitle": ""},
            {"symbol": "نماد3", "ins_code": "456", "cgrValCotTitle": ""},
        ])
        def lookup(code):
            if code == "123":
                return {"insCode": code, "cgrValCotTitle": "معاملات پیوسته", "cgrValCot": "N1", "flow": 1}
            return {"insCode": "999", "cgrValCotTitle": "معاملات پایانی", "cgrValCot": "N1"}
        enriched, audit = enrich_market3_metadata(frame, lookup)
        self.assertEqual(enriched.loc[0, "cgrValCot"], "N1")
        self.assertEqual(enriched.loc[1, "cgrValCotTitle"], "")
        self.assertEqual(audit["metadata_codes_recovered"], 1)
        self.assertEqual(audit["no_exact_match"], 1)

    def test_does_not_query_non_suffix3_or_existing_metadata(self):
        frame = pd.DataFrame([
            {"symbol": "فولاد", "ins_code": "1", "cgrValCotTitle": ""},
            {"symbol": "نماد3", "ins_code": "2", "cgrValCotTitle": "معاملات پایانی", "cgrValCot": "N1"},
        ])
        calls = []
        _, audit = enrich_market3_metadata(frame, lambda code: calls.append(code) or {})
        self.assertEqual(calls, [])
        self.assertEqual(audit["attempted"], 0)

    def test_group_code_without_title_does_not_trigger_redundant_lookup(self):
        frame = pd.DataFrame([{
            "symbol": "نماد3", "ins_code": "123",
            "cgrValCotTitle": "-'", "cgrValCot": "G3",
        }])
        calls = []
        enriched, audit = enrich_market3_metadata(
            frame,
            lambda code: calls.append(code) or {
                "insCode": code,
                "cgrValCotTitle": "معاملات پیوسته",
                "cgrValCot": "N1",
            },
        )
        self.assertEqual(calls, [])
        self.assertEqual(enriched.loc[0, "cgrValCotTitle"], "-'")
        self.assertEqual(enriched.loc[0, "cgrValCot"], "G3")
        self.assertEqual(audit["attempted"], 0)
        self.assertEqual(audit["marketwatch_codes_sufficient"], 1)
        self.assertEqual(audit["metadata_titles_unavailable"], 1)
        self.assertEqual(audit["metadata_title_status"], "not_provided_by_marketwatch")
        self.assertEqual(audit["metadata_code_status"], "available_from_marketwatch")
        self.assertEqual(audit["status"], "marketwatch_codes_sufficient")

    def test_placeholder_title_is_not_counted_as_recovered(self):
        frame = pd.DataFrame([{
            "symbol": "نماد3", "ins_code": "123",
            "cgrValCotTitle": "-'", "cgrValCot": "-",
        }])
        enriched, audit = enrich_market3_metadata(
            frame,
            lambda code: {
                "insCode": code,
                "cgrValCotTitle": "-'",
                "cgrValCot": "F3",
                "flowTitle": "بازار فرابورس",
                "flow": 2,
            },
        )
        self.assertEqual(enriched.loc[0, "cgrValCot"], "F3")
        self.assertEqual(audit["metadata_records_recovered"], 1)
        self.assertEqual(audit["metadata_codes_recovered"], 1)
        self.assertEqual(audit["metadata_titles_recovered"], 0)
        self.assertEqual(audit["metadata_titles_unavailable"], 1)
        self.assertEqual(audit["metadata_title_status"], "unavailable")
        self.assertEqual(audit["metadata_code_status"], "complete")
        self.assertEqual(audit["metadata_titles_unavailable_symbols"], ["نماد3"])

    def test_placeholder_only_metadata_is_reported_as_empty(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "ins_code": "123"}])
        _, audit = enrich_market3_metadata(
            frame,
            lambda code: {"insCode": code, "cgrValCotTitle": "-'", "cgrValCot": "-"},
        )
        self.assertEqual(audit["empty_metadata"], 1)
        self.assertEqual(audit["metadata_records_recovered"], 0)
        self.assertEqual(audit["metadata_titles_recovered"], 0)
        self.assertEqual(audit["metadata_codes_recovered"], 0)
        self.assertEqual(audit["metadata_titles_unavailable"], 1)
        self.assertEqual(audit["metadata_title_status"], "unavailable")

    def test_lookup_error_is_audited_not_silently_accepted(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "ins_code": "123"}])
        _, audit = enrich_market3_metadata(frame, lambda code: (_ for _ in ()).throw(TimeoutError("timeout")))
        self.assertEqual(audit["status"], "unavailable")
        self.assertEqual(len(audit["errors"]), 1)

    def test_related_code_is_not_accepted_as_exact_identity(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "ins_code": "123"}])
        _, audit = enrich_market3_metadata(
            frame, lambda code: {"insCode": "999", "insCode3": "123", "cgrValCot": "N1"}
        )
        self.assertEqual(audit["no_exact_match"], 1)
        self.assertEqual(audit["metadata_records_recovered"], 0)


if __name__ == "__main__":
    unittest.main()
