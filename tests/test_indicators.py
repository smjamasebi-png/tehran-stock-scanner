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
    def assert_same_value(self, left, right, label):
        if pd.isna(left):
            self.assertTrue(pd.isna(right), label)
        else:
            self.assertAlmostEqual(float(left), float(right), places=10, msg=label)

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

    def test_chikou_column_is_historical_close_at_lagged_plot_coordinate(self):
        history = sample_history(80)
        result = calculate_indicators(history)
        row = 50
        self.assertEqual(
            result.loc[row, "ICHIMOKU_CHIKOU_LAG"],
            history.loc[row - 26, "close"],
        )

    def test_all_current_indicator_values_are_prefix_causal(self):
        history = sample_history(100)
        full = calculate_indicators(history)
        cut = 75
        prefix = calculate_indicators(history.iloc[: cut + 1])

        columns = (
            "RSI_14", "MACD", "MACD_SIGNAL", "MACD_HIST",
            "BB_MIDDLE", "BB_UPPER", "BB_LOWER", "ATR_14",
            "PLUS_DI_14", "MINUS_DI_14", "ADX_14",
            "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN",
            "ICHIMOKU_CLOUD_A_NOW", "ICHIMOKU_CLOUD_B_NOW",
            "STOCH_K", "STOCH_D", "CCI_20", "OBV", "OBV_EMA_20",
            "MFI_14", "CMF_20", "WILLIAMS_R", "ROC_12",
            "ANCHORED_VWAP_60L", "AD_LINE", "AD_LINE_EMA_20",
            "RELATIVE_VOLUME_20", "BB_WIDTH", "KELTNER_UPPER",
            "KELTNER_LOWER", "BB_KC_SQUEEZE", "PULLBACK_QUALITY",
            "BB_WIDTH_PERCENTILE_120",
            "FIB_HIGH_120", "FIB_LOW_120", "DONCHIAN_UPPER_20",
            "DONCHIAN_LOWER_20", "DONCHIAN_MIDDLE_20",
        )
        for column in columns:
            self.assert_same_value(full.loc[cut, column], prefix.loc[cut, column], column)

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
            self.assert_same_value(full.loc[cut, column], prefix.loc[cut, column], column)

    def test_new_indicators_are_prefix_causal(self):
        history = sample_history(150)
        full = calculate_indicators(history)
        cut = 110
        prefix = calculate_indicators(history.iloc[:cut + 1])
        for column in ("ANCHORED_VWAP_60L", "AD_LINE", "AD_LINE_EMA_20",
                       "RELATIVE_VOLUME_20", "BB_WIDTH", "KELTNER_UPPER",
                       "KELTNER_LOWER", "PULLBACK_QUALITY",
                       "BB_WIDTH_PERCENTILE_120", "BB_KC_SQUEEZE"):
            self.assert_same_value(full.loc[cut, column], prefix.loc[cut, column], column)

    def test_full_indicator_row_matches_recalculated_historical_prefix(self):
        # The backtest precomputes indicators once on the complete history and
        # slices each historical prefix. This guards every current-row field
        # against future-data leakage, including newly added indicators.
        history = sample_history(260)
        full = calculate_indicators(history)

        for cut in (59, 75, 110, 149, 199, 240):
            prefix = calculate_indicators(history.iloc[: cut + 1])
            full_row = full.iloc[cut]
            prefix_row = prefix.iloc[-1]
            self.assertEqual(list(full.columns), list(prefix.columns))
            for column in full.columns:
                self.assert_same_value(
                    full_row[column],
                    prefix_row[column],
                    f"{column} at prefix end {cut}",
                )

    def test_trend_indicators_have_valid_direction_values_after_warmup(self):
        result = calculate_indicators(sample_history(100))
        st = result["SUPERTREND_DIRECTION"].iloc[20:]
        sar = result["SAR_DIRECTION"].iloc[20:]

        self.assertTrue(set(st.unique()).issubset({-1, 0, 1}))
        self.assertTrue(set(sar.unique()).issubset({-1, 0, 1}))
        self.assertTrue((st != 0).any())
        self.assertTrue((sar != 0).any())


    def test_long_market_history_indicator_stress_with_invalid_bars(self):
        # Reproduce the scale of a full-market per-symbol history calculation.
        history = sample_history(670)
        history.loc[120, ["high", "low"]] = np.nan
        history.loc[311, "volume"] = np.nan
        history.loc[500, "close"] = np.nan

        result = calculate_indicators(history)

        self.assertEqual(len(result), 670)
        for column in (
            "ANCHORED_VWAP_60L",
            "SUPERTREND",
            "SUPERTREND_DIRECTION",
            "SAR",
            "SAR_DIRECTION",
        ):
            self.assertIn(column, result.columns)
        self.assertTrue(result["SUPERTREND"].notna().any())
        self.assertTrue(result["SAR"].notna().any())
        self.assertTrue(set(result["SUPERTREND_DIRECTION"].dropna().unique()).issubset({-1, 0, 1}))
        self.assertTrue(set(result["SAR_DIRECTION"].dropna().unique()).issubset({-1, 0, 1}))


if __name__ == "__main__":
    unittest.main()
