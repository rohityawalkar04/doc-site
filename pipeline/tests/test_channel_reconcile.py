"""The reconciliation must still catch reels drift, and must not call the
independent long-form video drift.

The video module in `videos/` publishes to the same channel and keeps its own
state, so its titles will never be in the reels ledger. Before this distinction
existed, the first long-form upload would have failed every reels run's channel
check.
"""
import unittest

from reelforge.publish.youtube import title_key
from scripts.check_channel import reconcile


class ReconcileTests(unittest.TestCase):
    def test_a_reel_title_missing_from_the_ledger_is_still_drift(self):
        index = {title_key("Discipline Is A Promise"): "discipline-is-a-promise"}
        errors, _, _ = reconcile(["Discipline Is A Promise"], set(), index)
        self.assertEqual(len(errors), 1)
        self.assertIn("16 Nov", errors[0])

    def test_a_foreign_title_is_a_note_not_drift(self):
        index = {title_key("Discipline Is A Promise"): "discipline-is-a-promise"}
        errors, _, notes = reconcile(
            ["Discipline Is A Promise", "One Plank a Day"],
            {"discipline-is-a-promise"},
            index,
        )
        self.assertEqual(errors, [])
        self.assertTrue(any("One Plank a Day" in note for note in notes))

    def test_a_ledger_topic_absent_from_a_short_feed_is_a_warning(self):
        errors, warnings, _ = reconcile([], {"never-seen"}, {})
        self.assertEqual(errors, [])
        self.assertTrue(any("no video on the channel" in warning for warning in warnings))


if __name__ == "__main__":
    unittest.main()
