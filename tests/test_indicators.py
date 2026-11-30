import unittest

import numpy as np
import pandas as pd

from data.indicators import calculate_indicators


def sample_history(length=100):
    index = pd.RangeIndex(length)
    close = pd.Series(
        100 + np.arange(length) * 0.35 + 4 * np.sin(np.arange(length) / 5),
        index=index,
        dtype=float,
    )
    high = close + 1.5 + 0.2 * np.sin(np.arange(length) / 3)
    low = close - 1.4 - 0.2 * np.cos(np.arange(length) / 4)
    volume = 100_000 + (np.arange(length) % 11) * 1_000
    return pd.DataFrame(
        {"close": close, "high": high, "low": low, "volume": volume},
        index=index,
    )


class IndicatorCausalityTests(unittest.TestCase):
    def test_ichimoku_current_cloud_is_unshifted_and_plot_cloud_is_shifted(self):
        history = sample_history(90)
        result = calculate_indicators(history)

        row = 60
        expected_a = (
            result.loc[row, "ICHIMOKU_TENKAN"]
            + result.loc[row, "ICHIMOKU_KIJUN"]
        ) / 2
        expected_b = (
            history["high"].iloc[row - 51 : row + 1].max()
            + history["low"].iloc[row - 51 : row + 1].min()
        ) / 2

        self.assertAlmostEqual(result.loc[row, "ICHIMOKU_CLOUD_A_NOW"], expected_a)
        self.assertAlmostEqual(result.loc[row, "ICHIMOKU_CLOUD_B_NOW"], expected_b)
        self.assertAlmostEqual(
            result.loc[row + 26, "ICHIMOKU_SENKOU_A"],
            result.loc[row, "ICHIMOKU_CLOUD_A_NOW"],
        )
        self.assertAlmostEqual(
            result.loc[row + 26, "ICHIMOKU_SENKOU_B"],
            result.loc[row, "ICHIMOKU_CLOUD_B_NOW"],
        )

    def test_chikou_is_plot_only_past_close_not_a_forward_signal(self):
        history = sample_history(80)
        result = calculate_indicators(history)
        row = 50
        self.assertEqual(
            result.loc[row, "ICHIMOKU_CHIKOU_LAG"],
            history.loc[row - 26, "close"],
        )

    def test_supertrend_and_sar_are_prefix_causal(self):
        history = sample_history(100)
        full = calculate_indicators(history)
        cut = 75
        prefix = calculate_indicators(history.iloc[: cut + 1])

        for column in (
            "SUPERTREND",
            "SUPERTREND_DIRECTION",
            "SAR",
            "SAR_DIRECTION",
        ):
            left = full.loc[cut, column]
            right = prefix.loc[cut, column]
            if pd.isna(left):
                self.assertTrue(pd.isna(right), column)
            else:
                self.assertAlmostEqual(float(left), float(right), msg=column)

    def test_trend_indicators_have_valid_direction_values_after_warmup(self):
        result = calculate_indicators(sample_history(100))
        st = result["SUPERTREND_DIRECTION"].iloc[20:]
        sar = result["SAR_DIRECTION"].iloc[20:]

        self.assertTrue(set(st.unique()).issubset({-1, 0, 1}))
        self.assertTrue(set(sar.unique()).issubset({-1, 0, 1}))
        self.assertTrue((st != 0).any())
        self.assertTrue((sar != 0).any())


if __name__ == "__main__":
    unittest.main()
