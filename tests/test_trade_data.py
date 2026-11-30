import unittest

from data.trade_data import audit_trade_history, classify_canceled


class TradeHistoryAuditTests(unittest.TestCase):
    def test_canceled_flag_classification(self):
        self.assertEqual(classify_canceled(0), "valid")
        self.assertEqual(classify_canceled("0"), "valid")
        self.assertEqual(classify_canceled(False), "valid")
        self.assertEqual(classify_canceled(1), "canceled")
        self.assertEqual(classify_canceled("1"), "canceled")
        self.assertEqual(classify_canceled(True), "canceled")
        self.assertEqual(classify_canceled(None), "unknown")
        self.assertEqual(classify_canceled("unexpected"), "unknown")

    def test_exact_duplicate_is_counted_once(self):
        trade = {
            "nTran": 10, "hEven": 93000, "pTran": 100,
            "qTitTran": 500, "canceled": 0,
        }
        rows, summary = audit_trade_history(
            [trade, dict(trade)], daily_volume=500, daily_count=1
        )
        self.assertEqual(summary["exact_duplicate_rows"], 1)
        self.assertEqual(summary["valid_volume_after_dedup_and_cancellation"], 500)
        self.assertEqual(summary["valid_unique_trade_count"], 1)
        self.assertTrue(rows[1]["_is_exact_duplicate"])
        self.assertEqual(rows[1]["_counted_volume"], 0)

    def test_canceled_and_unknown_rows_are_not_valid_volume(self):
        rows = [
            {"nTran": 1, "qTitTran": 100, "canceled": 0},
            {"nTran": 2, "qTitTran": 200, "canceled": 1},
            {"nTran": 3, "qTitTran": 300},
        ]
        _, summary = audit_trade_history(rows)
        self.assertEqual(summary["valid_volume_after_dedup_and_cancellation"], 100)
        self.assertEqual(summary["canceled_rows"], 1)
        self.assertEqual(summary["unknown_status_rows"], 1)
        self.assertFalse(summary["volume_complete"])

    def test_same_ntran_with_different_payload_is_retained(self):
        rows = [
            {"nTran": 7, "hEven": 93000, "pTran": 100, "qTitTran": 100, "canceled": 0},
            {"nTran": 7, "hEven": 93001, "pTran": 101, "qTitTran": 200, "canceled": 0},
        ]
        enriched, summary = audit_trade_history(rows)
        self.assertEqual(summary["exact_duplicate_rows"], 0)
        self.assertEqual(summary["ntran_collision_groups"], 1)
        self.assertEqual(summary["valid_volume_after_dedup_and_cancellation"], 300)
        self.assertFalse(enriched[1]["_is_exact_duplicate"])
        self.assertFalse(summary["volume_complete"])
        self.assertFalse(summary["trade_count_complete"])

    def test_invalid_volume_is_reported_not_counted(self):
        rows = [
            {"nTran": 1, "qTitTran": -5, "canceled": 0},
            {"nTran": 2, "qTitTran": "not-a-number", "canceled": 0},
        ]
        _, summary = audit_trade_history(rows)
        self.assertEqual(summary["invalid_volume_rows"], 2)
        self.assertEqual(summary["valid_volume_after_dedup_and_cancellation"], 0)
        self.assertFalse(summary["volume_complete"])

    def test_daily_reconciliation_references(self):
        rows = [{"nTran": 1, "qTitTran": 250, "canceled": 0}]
        _, summary = audit_trade_history(rows, daily_volume=250, daily_count=1)
        self.assertEqual(summary["daily_volume_difference"], 0)
        self.assertEqual(summary["daily_count_difference"], 0)


if __name__ == "__main__":
    unittest.main()
