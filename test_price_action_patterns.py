import unittest
import numpy as np
import pandas as pd

from data.price_patterns import analyze_price_patterns
from data.price_action import analyze_price_action


def sample_history(n=90):
    x=np.arange(n,dtype=float)
    close=100+0.15*x+2*np.sin(x/4)
    return pd.DataFrame({
        "open":close-0.4,
        "high":close+1.0,
        "low":close-1.0,
        "close":close,
        "volume":1000+10*x,
    })


class PricePatternTests(unittest.TestCase):
    def test_short_history_is_not_classified(self):
        result=analyze_price_patterns(sample_history(20))
        self.assertEqual(result["status"],"insufficient_history")
        self.assertEqual(result["elliott"],[])

    def test_output_schema_and_pivot_count(self):
        result=analyze_price_patterns(sample_history())
        self.assertIn(result["status"],{"analyzed","insufficient_pivots"})
        self.assertIn("classical",result)
        self.assertIn("elliott",result)
        for group in (result["classical"],result["elliott"]):
            for item in group:
                self.assertIn(item["status"],{"forming","confirmed","confirmed_candidate","breakdown","invalidated"})
                self.assertGreaterEqual(item["confidence"],0)
                self.assertLessEqual(item["confidence"],1)


class PositivePatternDetectionTests(unittest.TestCase):
    @staticmethod
    def pivots(kinds_and_prices):
        return [
            {"index": i * 8 + 3, "kind": kind, "price": price}
            for i, (kind, price) in enumerate(kinds_and_prices)
        ]

    def test_head_and_shoulders_confirms_below_neckline(self):
        history = sample_history()
        history.loc[history.index[-1], "close"] = 99
        pivots = self.pivots([
            ("H", 110), ("L", 100), ("H", 120),
            ("L", 101), ("H", 111),
        ])
        found = analyze_price_patterns.__globals__["detect_classical_patterns"](history, pivots)
        pattern = next(item for item in found if item["name"] == "head_and_shoulders")
        self.assertEqual(pattern["status"], "confirmed")
        self.assertAlmostEqual(pattern["trigger"], 100.5)

    def test_double_bottom_confirms_above_intervening_peak(self):
        history = sample_history()
        history.loc[history.index[-1], "close"] = 112
        pivots = self.pivots([("L", 90), ("H", 110), ("L", 91)])
        found = analyze_price_patterns.__globals__["detect_classical_patterns"](history, pivots)
        pattern = next(item for item in found if item["name"] == "double_bottom")
        self.assertEqual(pattern["status"], "confirmed")
        self.assertEqual(pattern["trigger"], 110)

    def test_bullish_elliott_impulse_candidate(self):
        history = sample_history()
        history.loc[history.index[-1], "close"] = 151
        pivots = self.pivots([
            ("L", 100), ("H", 120), ("L", 110),
            ("H", 140), ("L", 125), ("H", 150),
        ])
        found = analyze_price_patterns.__globals__["detect_elliott_candidates"](history, pivots)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["direction"], "bullish")
        self.assertEqual(found[0]["status"], "confirmed_candidate")

    def test_unbroken_head_and_shoulders_remains_forming(self):
        history = sample_history()
        history.loc[history.index[-1], "close"] = 105
        pivots = self.pivots([
            ("H", 110), ("L", 100), ("H", 120),
            ("L", 101), ("H", 111),
        ])
        found = analyze_price_patterns.__globals__["detect_classical_patterns"](history, pivots)
        pattern = next(item for item in found if item["name"] == "head_and_shoulders")
        self.assertEqual(pattern["status"], "forming")


class PriceActionTests(unittest.TestCase):
    def test_short_history_is_not_classified(self):
        result=analyze_price_action(sample_history(20))
        self.assertEqual(result["status"],"insufficient_history")

    def test_market_structure_schema(self):
        result=analyze_price_action(sample_history())
        self.assertIn(result["market_structure"]["trend"],
                      {"bullish","bearish","range_or_transition","unclear"})
        self.assertIsInstance(result["candles"],list)
        self.assertIsInstance(result["setups"],list)

    def test_bullish_engulfing_is_detected(self):
        frame=sample_history(40)
        frame.loc[38,["open","close","high","low"]]=[105,100,106,99]
        frame.loc[39,["open","close","high","low"]]=[99,107,108,98]
        result=analyze_price_action(frame)
        names={x["name"] for x in result["candles"]}
        self.assertIn("bullish_engulfing",names)


if __name__=="__main__":
    unittest.main()
