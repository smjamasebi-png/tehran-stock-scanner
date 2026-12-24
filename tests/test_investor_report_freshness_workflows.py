from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class InvestorReportFreshnessWorkflowTests(unittest.TestCase):
    def test_core_scan_failure_marks_existing_latest_report_stale(self):
        workflow = (ROOT / ".github/workflows/main.yml").read_text(encoding="utf-8")
        self.assertIn("id: market_scan", workflow)
        self.assertIn("if: always() && steps.market_scan.outcome == 'failure'", workflow)
        self.assertIn("gh release edit latest-report --notes", workflow)
        self.assertIn("STALE / NOT CURRENT", workflow)

    def test_investor_report_requires_successful_source_and_latest_run_before_publish(self):
        workflow = (ROOT / ".github/workflows/investor-report.yml").read_text(encoding="utf-8")
        self.assertIn("Verify source scanner run completed successfully", workflow)
        self.assertIn('gh run view "$SOURCE_RUN_ID"', workflow)
        self.assertIn("latest_scan_id", workflow)
        self.assertIn('gh run list --workflow main.yml --branch main', workflow)
        self.assertIn("Refusing to publish an investor PDF from stale scanner run", workflow)
        self.assertIn("gh release edit latest-report --title", workflow)
        self.assertIn("if: failure() && inputs.publish_latest", workflow)

    def test_push_freshness_workflow_is_metadata_only_and_marks_failed_run(self):
        workflow = (ROOT / ".github/workflows/report-freshness.yml").read_text(encoding="utf-8")
        self.assertIn("push:", workflow)
        self.assertIn("branches: [main]", workflow)
        self.assertIn("actions: read", workflow)
        self.assertIn("contents: write", workflow)
        self.assertIn("GH_REPO: ${{ github.repository }}", workflow)
        self.assertIn("gh run list --workflow main.yml", workflow)
        self.assertIn("STALE / NOT CURRENT", workflow)
        self.assertNotIn("python scanner.py", workflow)


if __name__ == "__main__":
    unittest.main()
