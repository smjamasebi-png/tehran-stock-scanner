import unittest
import pandas as pd

from data.fund_universe import FIXED_FUNDS, build_target_fund_universe


class FundUniverseTests(unittest.TestCase):
    def test_builds_only_fixed_verified_funds_by_exact_ins_code(self):
        marketwatch = pd.DataFrame([
            {"ins_code": item["ins_code"], "symbol": item["symbol"], "name": item["name"]}
            for item in FIXED_FUNDS
        ])
        # Deliberately pass irrelevant loaders: the fixed universe must not
        # expand or depend on ambiguous Fund/GetFunds type semantics.
        funds, audit = build_target_fund_universe(
            marketwatch,
            fund_loader=lambda _kind: (_ for _ in ()).throw(AssertionError("must not query broad registry")),
        )
        self.assertEqual(set(funds["ins_code"]), {item["ins_code"] for item in FIXED_FUNDS})
        self.assertEqual(audit["included_by_type"], {"equity": 8, "leveraged": 5, "saffron": 2})
        self.assertEqual(audit["status"], "available")

    def test_missing_fixed_fund_is_reported_not_fuzzy_matched(self):
        marketwatch = pd.DataFrame([
            {"ins_code": "999", "symbol": "نهال", "name": "صندوق مشابه نهال"}
        ])
        funds, audit = build_target_fund_universe(marketwatch)
        self.assertTrue(funds.empty)
        self.assertEqual(audit["status"], "unavailable")
        self.assertEqual(audit["missing_from_marketwatch"][0]["symbol"], "اطلس")

    def test_duplicate_ins_code_is_not_silently_selected(self):
        item = FIXED_FUNDS[0]
        marketwatch = pd.DataFrame([
            {"ins_code": item["ins_code"], "symbol": item["symbol"]},
            {"ins_code": item["ins_code"], "symbol": item["symbol"]},
        ])
        funds, audit = build_target_fund_universe(marketwatch)
        self.assertNotIn(item["ins_code"], set(funds["ins_code"]))
        self.assertEqual(audit["duplicate_ins_code_matches"][0]["matches"], 2)

    def test_symbol_mismatch_is_rejected_even_when_ins_code_matches(self):
        item = FIXED_FUNDS[0]
        marketwatch = pd.DataFrame([
            {"ins_code": item["ins_code"], "symbol": "نماد اشتباه", "name": item["name"]}
        ])
        funds, audit = build_target_fund_universe(marketwatch)
        self.assertNotIn(item["ins_code"], set(funds["ins_code"]))
        self.assertEqual(audit["symbol_mismatches"][0]["expected_symbol"], item["symbol"])
        self.assertEqual(audit["symbol_mismatches"][0]["actual_symbol"], "نماد اشتباه")

    def test_missing_symbol_is_rejected_and_audited(self):
        item = FIXED_FUNDS[0]
        marketwatch = pd.DataFrame([{"ins_code": item["ins_code"], "name": item["name"]}])
        funds, audit = build_target_fund_universe(marketwatch)
        self.assertNotIn(item["ins_code"], set(funds["ins_code"]))
        self.assertEqual(audit["symbol_unverified"][0]["reason"], "symbol_missing")

    def test_arabic_persian_character_variants_are_normalized(self):
        item = FIXED_FUNDS[0]
        # Arabic yeh/kaf variants and ZWNJ are normalized, not fuzzy-matched.
        variant = item["symbol"].replace("ی", "ي").replace("ک", "ك")
        marketwatch = pd.DataFrame([{"ins_code": item["ins_code"], "symbol": variant}])
        funds, audit = build_target_fund_universe(marketwatch)
        self.assertIn(item["ins_code"], set(funds["ins_code"]))
        self.assertEqual(audit["symbol_mismatches"], [])

    def test_universe_is_exactly_eight_equity_two_saffron_and_five_leveraged(self):
        self.assertEqual(len(FIXED_FUNDS), 15)
        self.assertEqual(sum(x["fund_category"] == "equity" for x in FIXED_FUNDS), 8)
        self.assertEqual(sum(x["fund_category"] == "saffron" for x in FIXED_FUNDS), 2)
        self.assertEqual(sum(x["fund_category"] == "leveraged" for x in FIXED_FUNDS), 5)
        self.assertNotIn("رشد", {x["symbol"] for x in FIXED_FUNDS})


if __name__ == "__main__":
    unittest.main()
