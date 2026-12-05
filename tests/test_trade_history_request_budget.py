import unittest
from unittest.mock import Mock, patch

from data.market_data import get_trade_history


class TradeHistoryRequestBudgetTests(unittest.TestCase):
    def test_custom_timeout_and_retry_budget_are_forwarded(self):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"tradeHistory": []}
        with patch("data.market_data._http_get", return_value=response) as http_get:
            rows = get_trade_history(
                "12345", 20260101, timeout=(4, 10), retries=1
            )
        self.assertEqual(rows, [])
        http_get.assert_called_once()
        self.assertEqual(http_get.call_args.kwargs["timeout"], (4, 10))

    def test_invalid_retry_budget_is_rejected_before_network(self):
        with patch("data.market_data._http_get") as http_get:
            with self.assertRaises(ValueError):
                get_trade_history("12345", 20260101, retries=6)
        http_get.assert_not_called()

    def test_invalid_timeout_is_rejected_before_network(self):
        with patch("data.market_data._http_get") as http_get:
            with self.assertRaises(ValueError):
                get_trade_history("12345", 20260101, timeout=(0, 10))
        http_get.assert_not_called()

    def test_transient_server_error_uses_only_configured_retries(self):
        first = Mock()
        first.status_code = 503
        second = Mock()
        second.status_code = 200
        second.json.return_value = {"tradeHistory": []}
        with patch("data.market_data._http_get", side_effect=[first, second]) as http_get, patch(
            "data.market_data.time.sleep"
        ):
            rows = get_trade_history(
                "12345", 20260101, timeout=(4, 10), retries=1
            )
        self.assertEqual(rows, [])
        self.assertEqual(http_get.call_count, 2)


if __name__ == "__main__":
    unittest.main()
