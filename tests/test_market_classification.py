import unittest
import pandas as pd

from data.market_classification import classify_market3_instruments


class Market3ClassificationTests(unittest.TestCase):
    def test_user_confirmed_kazer3_is_tal(self):
        frame = pd.DataFrame([{"symbol": "کاذر۳", "cgrValCotTitle": ""}])
        regular, tal, unresolved, audit = classify_market3_instruments(frame)
        self.assertEqual(len(tal), 1)
        self.assertEqual(len(regular), 0)
        self.assertEqual(len(unresolved), 0)

    def test_explicit_tal_title_is_confirmed(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "cgrValCotTitle": "معاملات پایانی"}])
        _, tal, unresolved, _ = classify_market3_instruments(frame)
        self.assertEqual(len(tal), 1)
        self.assertEqual(len(unresolved), 0)

    def test_explicit_regular_market_title_remains_regular(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "cgrValCotTitle": "بازار اول"}])
        regular, tal, unresolved, _ = classify_market3_instruments(frame)
        self.assertEqual(len(regular), 1)
        self.assertEqual(len(tal), 0)
        self.assertEqual(len(unresolved), 0)

    def test_explicit_regular_market_group_code_classifies_regular(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "cgrValCot": "N1", "cgrValCotTitle": ""}])
        regular, tal, unresolved, _ = classify_market3_instruments(frame)
        self.assertEqual(len(regular), 1)
        self.assertTrue(tal.empty)
        self.assertTrue(unresolved.empty)

    def test_flow_code_alone_is_not_enough_to_classify_suffix3(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "flow": 1, "flowTitle": "بازار بورس", "cgrValCot": ""}])
        regular, tal, unresolved, _ = classify_market3_instruments(frame)
        self.assertTrue(regular.empty)
        self.assertTrue(tal.empty)
        self.assertEqual(len(unresolved), 1)

    def test_third_market_group_code_is_not_assumed_regular_or_tal(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "cgrValCot": "F3", "cgrValCotTitle": ""}])
        regular, tal, unresolved, _ = classify_market3_instruments(frame)
        self.assertTrue(regular.empty)
        self.assertTrue(tal.empty)
        self.assertEqual(len(unresolved), 1)


    def test_g3_compensation_code_requires_exact_base_symbol_match(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "cgrValCot": "G3", "cgrValCotTitle": "-'"}])
        regular, tal, special, audit = classify_market3_instruments(frame)
        self.assertTrue(regular.empty)
        self.assertTrue(tal.empty)
        self.assertEqual(len(special), 1)
        self.assertEqual(special.iloc[0]["special_market_classification"], "unresolved_special_variant")
        self.assertIn("G3", audit["compensation_market_group_codes"])
        self.assertEqual(audit["unresolved_special_variant_count"], 1)

    def test_suffix_variants_with_exact_base_match_are_separated(self):
        frame = pd.DataFrame([
            {"symbol": "نماد", "cgrValCot": "N1"},
            {"symbol": "نماد2", "cgrValCot": ""},
            {"symbol": "نماد3", "cgrValCot": "F3"},
            {"symbol": "نماد4", "cgrValCot": "B1"},
            {"symbol": "کاذر3", "cgrValCot": "G3"},
        ])
        regular, tal, special, audit = classify_market3_instruments(frame)
        self.assertEqual(regular["symbol"].tolist(), ["نماد"])
        self.assertEqual(tal["symbol"].tolist(), ["کاذر3"])
        by_symbol = dict(zip(special["symbol"], special["special_market_classification"]))
        self.assertEqual(by_symbol["نماد2"], "odd_lot_variant")
        self.assertEqual(by_symbol["نماد3"], "compensation_market_variant")
        self.assertEqual(by_symbol["نماد4"], "block_trade_variant")
        self.assertEqual(audit["odd_lot_variant_count"], 1)
        self.assertEqual(audit["compensation_market_variant_count"], 1)
        self.assertEqual(audit["block_trade_variant_count"], 1)

    def test_third_market_title_is_not_misclassified_by_exchange_name(self):
        frame = pd.DataFrame([{"symbol": "نماد3", "cgrValCotTitle": "بازار سوم فرابورس"}])
        regular, tal, unresolved, _ = classify_market3_instruments(frame)
        self.assertTrue(regular.empty)
        self.assertTrue(tal.empty)
        self.assertEqual(len(unresolved), 1)

    def test_ambiguous_suffix3_is_not_silently_scored(self):
        frame = pd.DataFrame([{"symbol": "نامشخص3", "cgrValCotTitle": None}])
        regular, tal, unresolved, audit = classify_market3_instruments(frame)
        self.assertEqual(len(regular), 0)
        self.assertEqual(len(tal), 0)
        self.assertEqual(len(unresolved), 1)
        self.assertEqual(audit["unresolved_suffix3_count"], 1)

    def test_non_suffix3_is_regular(self):
        frame = pd.DataFrame([{"symbol": "فولاد", "cgrValCotTitle": ""}])
        regular, tal, unresolved, _ = classify_market3_instruments(frame)
        self.assertEqual(len(regular), 1)
        self.assertTrue(tal.empty)
        self.assertTrue(unresolved.empty)


if __name__ == "__main__":
    unittest.main()
