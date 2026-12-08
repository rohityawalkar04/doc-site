import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from reelforge import ledger


class ScheduleLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger_path = Path(self.tmp.name) / "published.json"
        self.path_patch = patch.object(ledger, "_path", return_value=self.ledger_path)
        self.path_patch.start()

    def tearDown(self):
        self.path_patch.stop()
        self.tmp.cleanup()

    def test_daily_slots_are_the_six_requested_ist_times(self):
        self.assertEqual(
            ledger.REEL_SCHEDULE_TIMES,
            ("02:00", "06:00", "10:00", "14:00", "18:00", "22:00"),
        )

    def test_slot_is_due_inside_its_window(self):
        baseline = datetime(2026, 12, 7, 5, 28, tzinfo=ledger.IST)
        self.assertTrue(ledger.initialize_schedule(baseline))
        now = datetime(2026, 12, 7, 6, 3, tzinfo=ledger.IST)
        self.assertEqual(ledger.next_due_schedule_slot(now), "2026-12-07 06:00")

    def test_completed_slot_is_not_claimed_twice(self):
        ledger.initialize_schedule(datetime(2026, 12, 7, 5, 28, tzinfo=ledger.IST))
        ledger.add("topic-a", schedule_slot_ist="2026-12-07 06:00")
        now = datetime(2026, 12, 7, 6, 5, tzinfo=ledger.IST)
        self.assertIsNone(ledger.next_due_schedule_slot(now))

    def test_missed_slot_expires_when_the_next_slot_starts(self):
        # 06:00 never published. It stays retryable while its window is open and
        # is abandoned - not published late - once 10:00 begins.
        ledger.initialize_schedule(datetime(2026, 12, 7, 1, 0, tzinfo=ledger.IST))
        self.assertEqual(
            ledger.next_due_schedule_slot(datetime(2026, 12, 7, 9, 59, tzinfo=ledger.IST)),
            "2026-12-07 06:00",
        )
        self.assertEqual(
            ledger.next_due_schedule_slot(datetime(2026, 12, 7, 10, 0, tzinfo=ledger.IST)),
            "2026-12-07 10:00",
        )

    def test_no_backlog_is_drained_after_a_long_outage(self):
        # A week of unpublished slots must not queue up: six slots a day is
        # YouTube's six-upload cap, so a backlog would spend the quota at once.
        ledger.initialize_schedule(datetime(2026, 11, 30, 0, 0, tzinfo=ledger.IST))
        self.assertEqual(
            ledger.next_due_schedule_slot(datetime(2026, 12, 7, 14, 5, tzinfo=ledger.IST)),
            "2026-12-07 14:00",
        )

    def test_only_the_newest_started_slot_is_due(self):
        ledger.initialize_schedule(datetime(2026, 12, 7, 0, 30, tzinfo=ledger.IST))
        # 00:30 is after 22:00 the previous evening, so nothing is open yet.
        self.assertIsNone(
            ledger.next_due_schedule_slot(datetime(2026, 12, 7, 1, 0, tzinfo=ledger.IST))
        )
        # The 02:00 slot, then the 06:00 one, each in turn.
        self.assertEqual(
            ledger.next_due_schedule_slot(datetime(2026, 12, 7, 2, 4, tzinfo=ledger.IST)),
            "2026-12-07 02:00",
        )
        self.assertEqual(
            ledger.next_due_schedule_slot(datetime(2026, 12, 7, 6, 4, tzinfo=ledger.IST)),
            "2026-12-07 06:00",
        )

    def test_baseline_suppresses_slots_from_before_rollout(self):
        ledger.initialize_schedule(datetime(2026, 12, 7, 6, 30, tzinfo=ledger.IST))
        # 06:00 predates rollout; 10:00 has not started.
        self.assertIsNone(
            ledger.next_due_schedule_slot(datetime(2026, 12, 7, 9, 0, tzinfo=ledger.IST))
        )

    def test_baseline_is_not_reset_on_subsequent_runs(self):
        first = datetime(2026, 12, 7, 7, 28, tzinfo=ledger.IST)
        second = datetime(2026, 12, 7, 9, 0, tzinfo=ledger.IST)
        self.assertTrue(ledger.initialize_schedule(first))
        self.assertFalse(ledger.initialize_schedule(second))
        self.assertEqual(
            ledger._read()["schedule_initialized_at"],
            first.isoformat(timespec="seconds"),
        )

    def test_publishing_preserves_the_rollout_baseline(self):
        # This is the one that used to break the schedule: add() rebuilt the file
        # from two keys and deleted the baseline, so the next run re-initialised
        # at "now" and the slot before it was never published.
        baseline = datetime(2026, 12, 7, 5, 28, tzinfo=ledger.IST)
        ledger.initialize_schedule(baseline)
        ledger.add("topic-a", schedule_slot_ist="2026-12-07 06:00")
        self.assertEqual(
            ledger._read()["schedule_initialized_at"],
            baseline.isoformat(timespec="seconds"),
        )
        self.assertIsNone(
            ledger.next_due_schedule_slot(datetime(2026, 12, 7, 6, 5, tzinfo=ledger.IST))
        )
        self.assertEqual(
            ledger.next_due_schedule_slot(datetime(2026, 12, 7, 10, 1, tzinfo=ledger.IST)),
            "2026-12-07 10:00",
        )

    def test_window_closes_at_the_next_slot(self):
        self.assertEqual(
            ledger.schedule_window_closes_at(datetime(2026, 12, 7, 21, 0, tzinfo=ledger.IST)),
            "22:00 IST",
        )
        self.assertEqual(
            ledger.schedule_window_closes_at(datetime(2026, 12, 7, 23, 0, tzinfo=ledger.IST)),
            "02:00 IST",
        )


if __name__ == "__main__":
    unittest.main()
