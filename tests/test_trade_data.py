import unittest

from data.trade_data import audit_trade_sessions


class HistoricalTradeSessionAuditTests(unittest.TestCase):
    def test_canceled_rows_are_excluded_and_valid_volume_reconciles(self):
        result = audit_trade_sessions([{
            "date": 20261201,
            "daily_volume": 100,
            "rows": [
                {"nTran": 1, "canceled": 0, "qTitTran": 100},
                {"nTran": 2, "canceled": 1, "qTitTran": 25},
            ],
        }])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["canceled_rows_total"], 1)
        self.assertEqual(result["canceled_volume_total"], 25)
        self.assertTrue(result["sessions"][0]["valid_volume_matches_daily"])

    def test_volume_mismatch_is_not_marked_verified(self):
        result = audit_trade_sessions([{
            "date": 20261201,
            "daily_volume": 100,
            "rows": [{"nTran": 1, "canceled": 0, "qTitTran": 90}],
        }])
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["mismatch_sessions"], 1)

    def test_unknown_status_makes_session_incomplete(self):
        result = audit_trade_sessions([{
            "date": 20261201,
            "daily_volume": 100,
            "rows": [{"nTran": 1, "canceled": None, "qTitTran": 100}],
        }])
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["incomplete_sessions"], 1)
        self.assertEqual(result["unknown_rows_total"], 1)

    def test_exact_duplicate_is_deduplicated_before_reconciliation(self):
        row = {"nTran": 1, "canceled": 0, "qTitTran": 100}
        result = audit_trade_sessions([{
            "date": 20261201,
            "daily_volume": 100,
            "rows": [row, dict(row)],
        }])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["exact_duplicate_rows_total"], 1)

    def test_ntran_collision_makes_matching_volume_incomplete(self):
        result = audit_trade_sessions([{
            "date": 20261201,
            "daily_volume": 100,
            "rows": [
                {"nTran": 1, "canceled": 0, "qTitTran": 60, "price": 1000},
                {"nTran": 1, "canceled": 0, "qTitTran": 40, "price": 1010},
            ],
        }])
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["incomplete_sessions"], 1)
        self.assertEqual(result["verified_sessions"], 0)
        self.assertEqual(result["ntran_collision_groups_total"], 1)
        self.assertTrue(result["sessions"][0]["valid_volume_matches_daily"])
        self.assertEqual(result["sessions"][0]["ntran_collision_groups"], 1)

    def test_fetch_error_is_visible_as_partial_not_verified(self):
        result = audit_trade_sessions([{
            "date": 20261201,
            "daily_volume": 100,
            "error": "timeout",
        }])
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["unavailable_sessions"], 1)

    def test_empty_input_is_not_requested(self):
        self.assertEqual(audit_trade_sessions([])["status"], "not_requested")


if __name__ == "__main__":
    unittest.main()
