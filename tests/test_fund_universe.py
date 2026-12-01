import unittest
from unittest.mock import Mock, patch

import pandas as pd

from data.fund_universe import build_target_fund_universe
from data.market_data import get_funds_by_type


class FundUniverseTests(unittest.TestCase):
    def test_selects_stock_leveraged_and_saffron_only(self):
        marketwatch = pd.DataFrame([
            {"ins_code": "100", "symbol": "صندوقالف", "name": "صندوق سهامی الف", "trades": 100, "value": 10000},
            {"ins_code": "200", "symbol": "اهرم", "name": "صندوق اهرمی"},
            {"ins_code": "300", "symbol": "زعفران", "name": "صندوق زعفران"},
            {"ins_code": "400", "symbol": "طلا", "name": "صندوق طلا"},
        ])

        def loader(fund_type):
            if fund_type == 6:
                return pd.DataFrame([
                    {"insCode": "100", "mfName": "صندوق سهامی الف", "regNo": 1},
                    {"insCode": "200", "mfName": "صندوق اهرمی", "regNo": 2},
                ])
            return pd.DataFrame([
                {"insCode": "300", "mfName": "صندوق زعفران", "regNo": 3},
                {"insCode": "400", "mfName": "صندوق طلا", "regNo": 4},
            ])

        funds, audit = build_target_fund_universe(marketwatch, loader)
        self.assertEqual(set(funds["ins_code"]), {"100", "200", "300"})
        self.assertEqual(audit["included_by_type"], {
            "equity": 1, "leveraged": 1, "saffron": 1,
        })
        self.assertEqual(audit["excluded_non_saffron_commodity"], 1)
        self.assertEqual(audit["status"], "available")

    def test_maps_fund_name_to_unique_marketwatch_instrument(self):
        marketwatch = pd.DataFrame([
            {"ins_code": "555", "symbol": "صندوقنمونه", "name": "صندوق سرمایه گذاری نمونه", "trades": 20, "value": 2000},
        ])
        funds, audit = build_target_fund_universe(
            marketwatch,
            lambda fund_type: pd.DataFrame([{
                "mfName": "صندوق سرمایه گذاری نمونه", "regNo": 55,
            }]) if fund_type == 6 else pd.DataFrame(),
        )
        self.assertEqual(funds.iloc[0]["ins_code"], "555")
        self.assertEqual(funds.iloc[0]["symbol"], "صندوقنمونه")
        self.assertEqual(audit["included_count"], 1)

    def test_uses_exact_instrument_search_when_fund_registry_has_no_ins_code(self):
        calls = []
        def search(name):
            calls.append(name)
            return pd.DataFrame([{
                "insCode": "777", "lVal18AFC": "نمادصندوق",
                "lVal30": "صندوق سهامی نمونه",
            }])
        funds, audit = build_target_fund_universe(
            pd.DataFrame(),
            lambda fund_type: pd.DataFrame([{
                "mfName": "صندوق سهامی نمونه", "regNo": 77,
            }]) if fund_type == 6 else pd.DataFrame(),
            instrument_search_loader=search,
        )
        self.assertEqual(calls, ["صندوق سهامی نمونه"])
        # Exact identity resolution succeeds, but no live MarketWatch liquidity
        # exists, so it must not be ranked into the top-ten equity universe.
        self.assertTrue(funds.empty)
        self.assertEqual(audit["instrument_search_requests"], 1)
        self.assertEqual(audit["equity_candidates_without_liquidity"][0]["ins_code"], "777")

    def test_does_not_guess_when_marketwatch_match_is_ambiguous(self):
        marketwatch = pd.DataFrame([
            {"ins_code": "1", "symbol": "الف", "name": "صندوق سهامی الف"},
            {"ins_code": "2", "symbol": "ب", "name": "صندوق سهامی الف"},
        ])
        funds, audit = build_target_fund_universe(
            marketwatch,
            lambda fund_type: pd.DataFrame([{
                "mfName": "صندوق سهامی الف",
            }]) if fund_type == 6 else pd.DataFrame(),
        )
        self.assertTrue(funds.empty)
        self.assertEqual(audit["unmatched_count"], 1)

    def test_keeps_partial_source_failure_visible(self):
        def loader(fund_type):
            if fund_type == 6:
                raise TimeoutError("provider timeout")
            return pd.DataFrame([{"insCode": "3", "mfName": "صندوق زعفران"}])

        funds, audit = build_target_fund_universe(pd.DataFrame(), loader)
        self.assertEqual(funds["ins_code"].tolist(), ["3"])
        self.assertEqual(audit["status"], "partial")
        self.assertIn("TimeoutError", audit["errors"][0]["error"])

    def test_fund_endpoint_accepts_only_verified_target_types(self):
        with self.assertRaises(ValueError):
            get_funds_by_type(303)

    def test_fund_endpoint_unwraps_funds_list(self):
        response = Mock()
        response.json.return_value = {"funds": [{"mfName": "صندوق نمونه"}]}
        with patch("data.market_data._http_get", return_value=response) as http_get:
            frame = get_funds_by_type(6)
        self.assertEqual(frame.iloc[0]["mfName"], "صندوق نمونه")
        self.assertIn("/Fund/GetFunds/6", http_get.call_args.args[0])


    def test_limits_equity_funds_to_top_ten_by_trade_count_but_keeps_all_targets(self):
        rows = []
        funds = []
        for i in range(12):
            code = str(1000 + i)
            rows.append({"ins_code": code, "symbol": f"سهامی{i}", "name": f"صندوق سهامی{i}",
                         "trades": i + 1, "value": (i + 1) * 1000})
            funds.append({"insCode": code, "mfName": f"صندوق سهامی{i}", "regNo": i})
        rows.extend([
            {"ins_code": "2000", "symbol": "اهرم", "name": "صندوق اهرمی", "trades": 1, "value": 1},
            {"ins_code": "3000", "symbol": "زعفران", "name": "صندوق زعفران", "trades": 1, "value": 1},
        ])

        def loader(fund_type):
            if fund_type == 6:
                return pd.DataFrame(funds + [{"insCode": "2000", "mfName": "صندوق اهرمی", "regNo": 20}])
            return pd.DataFrame([{"insCode": "3000", "mfName": "صندوق زعفران", "regNo": 30}])

        selected, audit = build_target_fund_universe(pd.DataFrame(rows), loader)
        equity = selected[selected["fund_category"] == "equity"]
        self.assertEqual(len(equity), 10)
        self.assertNotIn("1000", set(equity["ins_code"]))
        self.assertIn("1011", set(equity["ins_code"]))
        self.assertEqual(set(selected[selected["fund_category"] == "leveraged"]["ins_code"]), {"2000"})
        self.assertEqual(set(selected[selected["fund_category"] == "saffron"]["ins_code"]), {"3000"})
        self.assertEqual(audit["equity_candidates_ranked"][0]["ins_code"], "1011")


if __name__ == "__main__":
    unittest.main()
