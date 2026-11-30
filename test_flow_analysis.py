import unittest

from data.flow_analysis import index_client_type_rows, summarize_client_type


class InvestorFlowTests(unittest.TestCase):
    def test_individual_and_legal_net_volume_and_power(self):
        row = {
            "insCode": "123", "buy_I_Volume": 900, "sell_I_Volume": 300,
            "buy_N_Volume": 200, "sell_N_Volume": 500,
            "buy_CountI": 30, "sell_CountI": 10,
            "buy_CountN": 2, "sell_CountN": 5,
        }
        result = summarize_client_type(row)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["individual_net_volume"], 600)
        self.assertEqual(result["legal_net_volume"], -300)
        self.assertEqual(result["individual_buy_power_ratio"], 1.0)

    def test_missing_fields_are_not_treated_as_zero(self):
        result = summarize_client_type({"buy_I_Volume": 100})
        self.assertEqual(result["status"], "incomplete")
        self.assertIsNone(result["metrics"]["legal_buy_volume"])

    def test_missing_record_is_unavailable(self):
        self.assertEqual(summarize_client_type(None)["status"], "unavailable")

    def test_bulk_index_uses_instrument_code(self):
        rows = [{"insCode": 12, "buy_I_Volume": 10}, {"insCode": "34"}]
        result = index_client_type_rows(rows)
        self.assertIn("12", result)
        self.assertIn("34", result)


if __name__ == "__main__":
    unittest.main()
