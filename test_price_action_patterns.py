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
