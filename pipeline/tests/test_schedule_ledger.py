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

    def test_daily_slots_are_six_am_seven_pm_and_ten_pm_ist(self):
        self.assertEqual(ledger.REEL_SCHEDULE_TIMES, ("06:00", "19:00", "22:00"))

    def test_next_due_slot_after_rollout_baseline_is_recoverable(self):
        baseline = datetime(2026, 12, 7, 5, 28, tzinfo=ledger.IST)
        self.assertTrue(ledger.initialize_schedule(baseline))
        now = datetime(2026, 12, 7, 6, 3, tzinfo=ledger.IST)
        self.assertEqual(ledger.next_due_schedule_slot(now), "2026-12-07 06:00")

    def test_completed_slot_is_not_claimed_twice(self):
        baseline = datetime(2026, 12, 7, 5, 28, tzinfo=ledger.IST)
        ledger.initialize_schedule(baseline)
        ledger.add("topic-a", schedule_slot_ist="2026-12-07 06:00")
        now = datetime(2026, 12, 7, 6, 5, tzinfo=ledger.IST)
        self.assertIsNone(ledger.next_due_schedule_slot(now))

    def test_oldest_missed_slot_is_recovered_first(self):
        baseline = datetime(2026, 12, 7, 1, 0, tzinfo=ledger.IST)
        ledger.initialize_schedule(baseline)
        now = datetime(2026, 12, 7, 14, 5, tzinfo=ledger.IST)
        self.assertEqual(ledger.next_due_schedule_slot(now), "2026-12-07 06:00")

    def test_recovery_window_covers_seven_days_but_expires_older_slots(self):
        baseline = datetime(2026, 11, 30, 0, 0, tzinfo=ledger.IST)
        ledger.initialize_schedule(baseline)
        now = datetime(2026, 12, 7, 10, 5, tzinfo=ledger.IST)
        self.assertEqual(ledger.next_due_schedule_slot(now), "2026-11-30 19:00")
        self.assertEqual(
            ledger.next_due_schedule_slot(now, recovery_hours=24),
            "2026-12-06 19:00",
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


if __name__ == "__main__":
    unittest.main()
