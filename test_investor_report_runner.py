"""Tests for the isolated investor-report runner."""
import unittest

from generate_investor_report import select_top_candidates


class InvestorReportRunnerTests(unittest.TestCase):
    def test_selects_unique_top_candidates_in_rank_order(self):
        summary = {
            "candidate_lists": {
                "lists": {
                    "top_20_stocks": [
                        {"symbol": "الف", "ins_code": "100", "score": 90},
                        {"symbol": "ب", "ins_code": "200", "score": 89},
                        {"symbol": "الف-تکراری", "ins_code": "100", "score": 88},
                        {"symbol": "ج", "ins_code": "300", "score": 87},
                    ]
                }
            }
        }
        selected = select_top_candidates(summary, limit=20)
        self.assertEqual([x["ins_code"] for x in selected], ["100", "200", "300"])

    def test_candidate_limit_is_respected(self):
        summary = {"candidate_lists": {"lists": {"top_20_stocks": [
            {"symbol": str(i), "ins_code": str(i)} for i in range(25)
        ]}}}
        selected = select_top_candidates(summary, limit=10)
        self.assertEqual(len(selected), 10)
        self.assertEqual(selected[-1]["ins_code"], "9")

    def test_missing_candidate_structure_returns_empty_list(self):
        self.assertEqual(select_top_candidates({}), [])
        self.assertEqual(select_top_candidates({"candidate_lists": None}), [])

    def test_zero_limit_returns_no_candidates(self):
        summary = {"candidate_lists": {"lists": {"top_20_stocks": [
            {"symbol": "الف", "ins_code": "100"}
        ]}}}
        self.assertEqual(select_top_candidates(summary, limit=0), [])


if __name__ == "__main__":
    unittest.main()
