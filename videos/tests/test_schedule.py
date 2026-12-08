"""The video scheduler's own rules, and the story bank it publishes from.

These are the tests that matter for an unattended channel: a slot must be
claimable in its window and nowhere else, a published story must never be
published again, and the bank must actually be able to produce a 3-4 minute
video.
"""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import yaml

from videos import schedule


class SlotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "published.json"
        path.write_text('{"initialized_at": "2026-12-09T00:00:00+05:30", "published": []}')
        self.path_patch = patch.object(schedule, "STATE", path)
        self.path_patch.start()
        self.path = path

    def tearDown(self):
        self.path_patch.stop()
        self.tmp.cleanup()

    def at(self, day, hour, minute=0):
        return datetime(2026, 12, day, hour, minute, tzinfo=schedule.IST)

    def test_nothing_is_due_before_the_slot(self):
        self.assertIsNone(schedule.next_due_slot(self.at(9, 22, 59)))
        self.assertIsNone(schedule.next_due_slot(self.at(9, 14)))

    def test_slot_is_due_from_23_00(self):
        self.assertEqual(schedule.next_due_slot(self.at(9, 23, 0)), "2026-12-09 23:00")
        self.assertEqual(schedule.next_due_slot(self.at(9, 23, 40)), "2026-12-09 23:00")

    def test_window_crosses_midnight_and_ends_before_the_0600_reel(self):
        # The 02:00 reel must never find a video job still trying for last night.
        self.assertEqual(schedule.next_due_slot(self.at(10, 1)), "2026-12-09 23:00")
        self.assertEqual(schedule.next_due_slot(self.at(10, 5, 59)), "2026-12-09 23:00")
        self.assertIsNone(schedule.next_due_slot(self.at(10, 6, 0)))

    def test_published_slot_is_not_claimed_twice(self):
        schedule.record("2026-12-09 23:00", "some-story")
        self.assertIsNone(schedule.next_due_slot(self.at(9, 23, 30)))
        # ...and the next night is a new slot.
        self.assertEqual(schedule.next_due_slot(self.at(10, 23, 5)), "2026-12-10 23:00")

    def test_a_blocked_slot_consumes_the_slot_but_not_the_story(self):
        schedule.record("2026-12-09 23:00", "some-story", status="blocked")
        self.assertIsNone(schedule.next_due_slot(self.at(9, 23, 30)))
        self.assertNotIn("some-story", schedule.used_story_ids())

    def test_a_slot_before_rollout_is_not_due(self):
        self.path.write_text('{"initialized_at": "2026-12-10T00:30:00+05:30", "published": []}')
        self.assertIsNone(schedule.next_due_slot(self.at(10, 1)))

    def test_corrupt_state_fails_closed(self):
        self.path.write_text('{"published": [')
        with self.assertRaisesRegex(RuntimeError, "not valid JSON"):
            schedule.next_due_slot(self.at(9, 23, 30))


class StoryBankTests(unittest.TestCase):
    def test_next_story_skips_what_was_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "published.json"
            state.write_text('{"published": []}')
            with patch.object(schedule, "STATE", state):
                first = schedule.next_story()
                schedule.record("slot-1", first)
                second = schedule.next_story()
                self.assertNotEqual(first, second)

    def test_every_story_fits_the_four_minute_window(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import validate

        paths = sorted(validate.STORIES.glob("*/story.yaml"))
        self.assertGreaterEqual(len(paths), 3, "the bank needs at least three stories")
        for path in paths:
            story = yaml.safe_load(path.read_text(encoding="utf-8"))
            words = sum(len(str(scene["narration"]).split()) for scene in story["scenes"])
            self.assertGreaterEqual(words, validate.MIN_WORDS, f"{path} is too short")
            self.assertLessEqual(words, validate.MAX_WORDS, f"{path} is too long")

    def test_no_story_reaches_for_a_motif_that_cannot_be_drawn(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import validate

        for path in validate.STORIES.glob("*/story.yaml"):
            story = yaml.safe_load(path.read_text(encoding="utf-8"))
            for scene in story["scenes"]:
                self.assertIn(scene.get("motif", "sky"), validate.MOTIFS, path.name)


if __name__ == "__main__":
    unittest.main()
