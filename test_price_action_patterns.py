import unittest
import numpy as np
import pandas as pd

from data.price_patterns import analyze_price_patterns, detect_classical_patterns, detect_elliott_candidates
from data.fibonacci import analyze_fibonacci
from data.divergence import analyze_divergences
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

    def test_nullable_object_ohlc_values_are_handled(self):
        history = sample_history(120).astype(object)
        history.loc[30, "high"] = pd.NA
        history.loc[47, "low"] = pd.NA
        result = analyze_price_patterns(history)
        self.assertIn(result["status"], {"analyzed", "insufficient_pivots"})
        self.assertIsInstance(result["classical"], list)
        self.assertIsInstance(result["elliott"], list)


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
        found = detect_classical_patterns(history, pivots)
        pattern = next(item for item in found if item["name"] == "head_and_shoulders")
        self.assertEqual(pattern["status"], "confirmed")
        self.assertAlmostEqual(pattern["trigger"], 100.5)

    def test_double_bottom_confirms_above_intervening_peak(self):
        history = sample_history()
        history.loc[history.index[-1], "close"] = 112
        pivots = self.pivots([("L", 90), ("H", 110), ("L", 91)])
        found = detect_classical_patterns(history, pivots)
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
        found = detect_elliott_candidates(history, pivots)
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



class FibonacciAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.history=sample_history()
        self.pivots=[{"index":10,"kind":"L","price":100.0},{"index":20,"kind":"H","price":150.0},{"index":28,"kind":"L","price":130.0}]
    def test_bullish_retracement_extensions_and_time(self):
        self.history.loc[self.history.index[-1],"close"]=130
        r=analyze_fibonacci(self.history,self.pivots)
        self.assertEqual(r["direction"],"bullish")
        levels={x["ratio"]:x["level"] for x in r["retracements"]}
        self.assertAlmostEqual(levels[0.382],130.9)
        ext={x["ratio"]:x["level"] for x in r["extensions"]}
        self.assertAlmostEqual(ext[1.618],210.9)
        self.assertEqual(len(r["time_projections"]),3)
    def test_bearish_retracement(self):
        p=[{"index":10,"kind":"H","price":150.0},{"index":20,"kind":"L","price":100.0}]
        self.history.loc[self.history.index[-1],"close"]=125
        r=analyze_fibonacci(self.history,p)
        self.assertEqual(r["direction"],"bearish")
        levels={x["ratio"]:x["level"] for x in r["retracements"]}
        self.assertAlmostEqual(levels[0.5],125.0)
    def test_insufficient_pivots(self):
        r=analyze_fibonacci(self.history,[])
        self.assertEqual(r["status"],"insufficient_pivots")
        self.assertEqual(r["retracements"],[])
    def test_latest_confirmed_pivot_excludes_right_edge_window(self):
        r=analyze_fibonacci(sample_history())
        if r["anchors"]:
            self.assertLess(r["anchors"]["end_index"],len(self.history)-3)


class DivergenceDetectionTests(unittest.TestCase):
    def make_inputs(self, kind, p1, p2, o1, o2):
        history=sample_history(80)
        pivots=[{"index":20,"kind":kind,"price":p1},{"index":40,"kind":"H" if kind=="L" else "L","price":120.0},{"index":60,"kind":kind,"price":p2}]
        indicators=pd.DataFrame({"RSI_14":[50.0]*80,"MACD_HIST":[0.0]*80,"MFI_14":[50.0]*80})
        indicators.loc[20,"RSI_14"]=o1
        indicators.loc[60,"RSI_14"]=o2
        return history,indicators,pivots
    def names(self,kind,p1,p2,o1,o2):
        h,i,p=self.make_inputs(kind,p1,p2,o1,o2)
        return {x["name"] for x in analyze_divergences(h,i,pivots=p)["signals"]}
    def test_regular_bullish(self):
        self.assertIn("regular_bullish",self.names("L",100,95,30,40))
    def test_regular_bearish(self):
        self.assertIn("regular_bearish",self.names("H",120,130,75,65))
    def test_hidden_bullish(self):
        self.assertIn("hidden_bullish",self.names("L",95,100,40,30))
    def test_hidden_bearish(self):
        self.assertIn("hidden_bearish",self.names("H",130,120,60,70))
    def test_stale_second_pivot_is_not_reported(self):
        h,i,p=self.make_inputs("L",100,95,30,40)
        p[-1]["index"]=10
        result=analyze_divergences(h,i,pivots=p,max_pivot_age=20)
        self.assertEqual(result["signals"],[])
    def test_missing_oscillator_values_are_ignored(self):
        h,i,p=self.make_inputs("L",100,95,30,40)
        i.loc[60,"RSI_14"]=float("nan")
        result=analyze_divergences(h,i,pivots=p)
        self.assertFalse(any(x["oscillator"]=="RSI_14" for x in result["signals"]))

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
