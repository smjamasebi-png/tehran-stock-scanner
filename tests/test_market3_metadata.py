import unittest
import pandas as pd

from data.market3_metadata import enrich_market3_metadata


class Market3MetadataTests(unittest.TestCase):
    def test_only_exact_ins_code_match_can_enrich_metadata(self):
        frame = pd.DataFrame([
            {"symbol": "نماد3", "ins_code": "123", "cgrValCotTitle": ""},
            {"symbol": "نماد3", "ins_code": "456", "cgrValCotTitle": ""},
        ])
        def lookup(symbol):
            return [
                {"insCode": "123", "cgrValCotTitle": "بازار اول", "flowTitle": "بورس"},
                {"insCode": "999", "cgrValCotTitle": "معاملات پایانی"},
            ]
        enriched, audit = enrich_market3_metadata(frame, lookup)
        self.assertEqual(enriched.loc[0, "cgrValCotTitle"], "بازار اول")
        self.assertEqual(enriched.loc[1, "cgrValCotTitle"], "")
        self.assertEqual(audit["metadata_titles_recovered"], 1)
        self.assertEqual(audit["no_exact_match"], 1)

    def test_does_not_query_non_suffix3_or_existing_metadata(self):
        frame = pd.DataFrame([
            {"symbol": "فولاد", "ins_code": "1", "cgrValCotTitle": ""},
            {"symbol": "نماد3", "ins_code": "2", "cgrValCotTitle": "معاملات پایانی"},
        ])
        calls = []
        enriched, audit = enrich_market3_metadata(frame, lambda s: calls.append(s) or [])
        self.assertEqual(calls, [])
        self.assertEqual(audit["attempted"], 0)

    def test_lookup_error_is_audited_not_silently_accepted(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "ins_code": "123"}])
        enriched, audit = enrich_market3_metadata(
            frame, lambda s: (_ for _ in ()).throw(TimeoutError("timeout"))
        )
        self.assertEqual(audit["status"], "unavailable")
        self.assertEqual(len(audit["errors"]), 1)
        self.assertEqual(enriched.loc[0, "cgrValCotTitle"], None)


if __name__ == "__main__":
    unittest.main()
