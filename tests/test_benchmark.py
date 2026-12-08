import unittest
from unittest.mock import Mock, patch

from data.benchmark import BENCHMARK_INSTRUMENTS, normalize_index_history
from data.market_data import get_index_history


class BenchmarkIndexHistoryTests(unittest.TestCase):


    @patch("data.market_data._http_get")
    def test_fetches_index_history_from_index_specific_endpoint(self, mock_http_get):
        code = BENCHMARK_INSTRUMENTS["tedpix"]
        response = Mock()
        response.json.return_value = {
            "indexB2": [{
                "insCode": code,
                "dEven": 20260102,
                "xNivInuClMresIbs": 100.0,
            }]
        }
        mock_http_get.return_value = response

        frame = get_index_history(code)

        requested_url = mock_http_get.call_args.args[0]
        self.assertIn(f"/Index/GetIndexB2History/{code}", requested_url)
        self.assertEqual(frame.to_dict("records"), [{"date": 20260102, "close": 100.0}])

    def test_tedpix_uses_current_published_instrument_code(self):
        self.assertEqual(BENCHMARK_INSTRUMENTS["tedpix"], "32097828799138957")

    def test_normalizes_index_b2_history(self):
        code = BENCHMARK_INSTRUMENTS["tedpix"]
        frame = normalize_index_history({
            "indexB2": [
                {"insCode": code, "dEven": 20260103, "xNivInuClMresIbs": 105.5},
                {"insCode": code, "dEven": 20260102, "xNivInuClMresIbs": 100.0},
                {"insCode": code, "dEven": 20260103, "xNivInuClMresIbs": 106.0},
            ]
        }, code)
        self.assertEqual(frame["date"].tolist(), [20260102, 20260103])
        self.assertEqual(frame["close"].tolist(), [100.0, 106.0])

    def test_empty_history_returns_empty_frame(self):
        frame = normalize_index_history({"indexB2": []}, BENCHMARK_INSTRUMENTS["tedpix"])
        self.assertTrue(frame.empty)
        self.assertEqual(list(frame.columns), ["date", "close"])

    def test_mismatched_index_identity_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            normalize_index_history({
                "indexB2": [{
                    "insCode": BENCHMARK_INSTRUMENTS["equal_weighted"],
                    "dEven": 20260102,
                    "xNivInuClMresIbs": 100.0,
                }]
            }, BENCHMARK_INSTRUMENTS["tedpix"])

    def test_invalid_nonpositive_observations_are_excluded(self):
        code = BENCHMARK_INSTRUMENTS["tedpix"]
        frame = normalize_index_history({
            "indexB2": [
                {"insCode": code, "dEven": 20260102, "xNivInuClMresIbs": 0},
                {"insCode": code, "dEven": 20260103, "xNivInuClMresIbs": 101.0},
            ]
        }, code)
        self.assertEqual(frame.to_dict("records"), [{"date": 20260103, "close": 101.0}])


if __name__ == "__main__":
    unittest.main()
