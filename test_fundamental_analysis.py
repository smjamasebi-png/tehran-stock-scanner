import unittest

from data.fundamental_analysis import (
    compare_monthly_product_activity, score_financial_statements,
)


def statement(**overrides):
    data = {
        "unit": "million_rial", "currency": "IRR", "consolidation": "consolidated",
        "period_months": 12, "period_end": "1404/12/29",
        "units_verified": True, "periods_verified": True, "audited": True,
        "revenue": 1000, "operating_profit": 180, "net_profit": 120,
        "total_assets": 1500, "total_liabilities": 600, "equity": 900,
        "operating_cash_flow": 150,
    }
    data.update(overrides)
    return data


class FundamentalAnalysisTests(unittest.TestCase):
    def test_computes_ratios_only_for_comparable_verified_statements(self):
        current = statement(period_end="1405/12/29", revenue=1300, operating_profit=260, net_profit=156)
        prior = statement(period_end="1404/12/29", revenue=1000, operating_profit=200, net_profit=120, equity=800)
        result = score_financial_statements(current, prior)
        self.assertEqual(result["status"], "calculated_diagnostic")
        self.assertEqual(result["metrics"]["revenue_growth_pct"], 30.0)
        self.assertGreater(result["score"], 0)

    def test_refuses_unverified_units_or_mismatched_period_basis(self):
        current = statement(units_verified=False)
        prior = statement(period_end="1404/12/29")
        self.assertEqual(score_financial_statements(current, prior)["status"], "not_comparable")
        mismatch = statement(currency="USD")
        self.assertIn("mismatched_currency", score_financial_statements(mismatch, prior)["issues"])

    def test_refuses_missing_or_nonpositive_denominators(self):
        current = statement(total_assets=0)
        prior = statement(period_end="1404/12/29")
        result = score_financial_statements(current, prior)
        self.assertEqual(result["score"], None)
        self.assertIn("nonpositive_total_assets", result["issues"])

    def test_monthly_production_sales_compare_requires_verified_units_and_periods(self):
        rows = [{"product": "محصول الف", "production_quantity": 120, "sales_quantity": 100,
                 "sales_amount": 5000, "sales_rate": 50}]
        prior = [{"product": "محصول الف", "production_quantity": 100, "sales_quantity": 80,
                  "sales_amount": 4000, "sales_rate": 50}]
        denied = compare_monthly_product_activity(rows, prior, units_verified=False, periods_verified=True)
        self.assertEqual(denied["status"], "not_comparable")
        result = compare_monthly_product_activity(rows, prior, units_verified=True, periods_verified=True)
        self.assertEqual(result["products"][0]["sales_quantity_growth_pct"], 25.0)


if __name__ == "__main__":
    unittest.main()
