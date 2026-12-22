"""Guard the point-in-time archive against intraday/manual captures."""
from pathlib import Path
import unittest


class UniverseArchiveWorkflowTests(unittest.TestCase):
    def test_only_the_after_close_schedule_can_publish_universe_history(self):
        workflow = Path(".github/workflows/main.yml").read_text(encoding="utf-8")
        expected = 'if [[ "${GITHUB_EVENT_NAME}" == "schedule" && "${GITHUB_EVENT_SCHEDULE:-}" == "0 10 * * 0-3,6" ]]; then'
        self.assertIn(expected, workflow)
        self.assertIn("cron: '0 10 * * 0-3,6'", workflow)
        self.assertNotIn("15 9 * * 0-3,6", workflow)

    def test_manual_and_push_events_are_not_archive_triggers(self):
        workflow = Path(".github/workflows/main.yml").read_text(encoding="utf-8")
        self.assertNotIn('if [[ "${GITHUB_EVENT_NAME}" != "schedule" ||', workflow)


if __name__ == "__main__":
    unittest.main()
