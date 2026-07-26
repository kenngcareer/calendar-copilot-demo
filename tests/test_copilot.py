from __future__ import annotations

import unittest
from datetime import date, datetime

from calendar_sources import GOOGLE_SCOPES, CalendarBlock, add_demo_focus_block, demo_calendar
from copilot import PlanningPreferences, build_copilot, find_candidates, run_copilot


class CopilotTests(unittest.TestCase):
    def test_candidates_do_not_overlap_busy_blocks(self) -> None:
        monday = date(2026, 7, 27)
        blocks = demo_calendar(monday)
        preferences = PlanningPreferences(duration_minutes=60, workday_start_hour=9, workday_end_hour=17)

        candidates = find_candidates(blocks, monday, preferences)

        self.assertTrue(candidates)
        for candidate in candidates:
            self.assertFalse(any(candidate.start < block.end and candidate.end > block.start for block in blocks))

    def test_afternoon_preference_changes_top_candidate(self) -> None:
        monday = date(2026, 7, 27)
        blocks = [CalendarBlock("busy", "Busy", datetime(2026, 7, 27, 10), datetime(2026, 7, 27, 11))]
        preferences = PlanningPreferences(
            duration_minutes=60,
            workday_start_hour=9,
            workday_end_hour=17,
            avoid_mornings=True,
            days_to_search=1,
        )

        candidates = find_candidates(blocks, monday, preferences)

        self.assertGreaterEqual(candidates[0].start.hour, 12)

    def test_agent_proposes_without_writing_any_calendar_event(self) -> None:
        monday = date(2026, 7, 27)
        blocks = demo_calendar(monday)
        graph = build_copilot(lambda _start, _end: blocks)
        preferences = PlanningPreferences(duration_minutes=45, workday_start_hour=9, workday_end_hour=17)

        result = run_copilot(graph, "Protect time for interview prep.", preferences, monday, "test calendar")

        self.assertEqual(result["status"], "awaiting_approval")
        self.assertTrue(result["proposal"])
        self.assertNotIn("write", " ".join(event["detail"].lower() for event in result["trace"]))
        self.assertEqual(len(blocks), 6)

    def test_approval_helper_changes_only_the_local_demo_calendar(self) -> None:
        blocks = demo_calendar(date(2026, 7, 27))
        updated = add_demo_focus_block(blocks, datetime(2026, 7, 27, 13), datetime(2026, 7, 27, 14))

        self.assertEqual(len(blocks), 6)
        self.assertEqual(len(updated), 7)
        self.assertEqual(updated[-1].kind, "focus")

    def test_google_adapter_requests_availability_only_scope(self) -> None:
        self.assertEqual(GOOGLE_SCOPES, ["https://www.googleapis.com/auth/calendar.freebusy"])


if __name__ == "__main__":
    unittest.main()
