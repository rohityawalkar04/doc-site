"""The two guards that decide whether a file may be uploaded.

Both are cheap to test and expensive to get wrong: a corrupt ledger read as
"nothing published" re-uploads what is live, and a file published at the wrong
length or shape cannot be fixed in place on either platform.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from reelforge import config, ledger, spec, state
from reelforge import publish as publish_mod

HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _clip(directory: Path, seconds: float = 2.0, size: str = "1080x1920") -> Path:
    out = directory / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", f"testsrc=s={size}:d={seconds}:r=30",
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
         "-t", str(seconds),
         "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2",
         str(out)],
        check=True, capture_output=True, text=True,
    )
    return out


class LedgerFailClosedTests(unittest.TestCase):
    def test_missing_ledger_is_empty_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(ledger, "_path", return_value=Path(tmp) / "absent.json"):
                self.assertEqual(ledger.load(), [])

    def test_corrupt_ledger_refuses_instead_of_reading_as_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "published.json"
            path.write_text('{"published": [{"topic_id": "a"}')  # truncated write
            with patch.object(ledger, "_path", return_value=path):
                with self.assertRaisesRegex(RuntimeError, "not valid JSON"):
                    ledger.load()
                # The guard that actually matters: "does the ledger know this?"
                with self.assertRaisesRegex(RuntimeError, "not valid JSON"):
                    ledger.is_published("anything")


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe not installed")
class SpecTests(unittest.TestCase):
    def test_portrait_clip_fails_only_on_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip = _clip(Path(tmp))
            problems = spec.violations(clip, fmt="reel")
            self.assertEqual([label for label, _ in problems], ["duration 30-60s"],
                             f"unexpected violations: {problems}")

    def test_landscape_clip_is_not_a_reel(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip = _clip(Path(tmp), size="1920x1080")
            labels = [label for label, _ in spec.violations(clip, fmt="reel")]
            self.assertIn("aspect 9:16", labels)

    def test_unreadable_file_is_a_violation_not_a_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            problems = spec.violations(Path(tmp) / "missing.mp4", fmt="reel")
            self.assertEqual([label for label, _ in problems], ["unverifiable"])

    def test_publish_refuses_a_file_that_breaks_the_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip = _clip(Path(tmp))
            store = state.Store(Path(tmp) / "db.sqlite")
            meta = {"topic_id": "spec-topic", "title": "Spec topic", "format": "reel"}
            store.add_reel("spec-reel", "spec-topic", "Spec topic", meta)
            store.set_status("spec-reel", "rendered", str(clip), meta=meta)

            with patch.object(ledger, "_path", return_value=Path(tmp) / "published.json"):
                result = publish_mod.publish(
                    config.Config({}), store, "spec-reel", ["youtube"], dry_run=False
                )
                # Nothing was recorded, so the topic stays unpublished and retryable.
                self.assertEqual(ledger.load(), [])

            self.assertIn("_failures", result)
            self.assertIn("SpecUnacceptable", result["_failures"]["youtube"])
            self.assertIsNone(store.pub("spec-reel", "youtube"))


if __name__ == "__main__":
    unittest.main()
