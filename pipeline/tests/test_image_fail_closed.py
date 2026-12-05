from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from reelforge import health, ledger, visuals


class ImageFailClosedTests(unittest.TestCase):
    def test_blank_image_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "blank.bmp"
            Image.new("RGB", (1024, 1024), "black").save(path, format="BMP")
            valid, reason = visuals._valid_ai_image(path)
            self.assertFalse(valid)
            self.assertIn("flat/blank", reason)

    def test_real_image_passes_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.jpg"
            image = Image.effect_noise((512, 768), 80).convert("RGB")
            image.save(path, quality=95)
            valid, reason = visuals._valid_ai_image(path)
            self.assertTrue(valid, reason)

    def test_missing_scene_image_aborts_instead_of_using_gradient(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"visuals.ai_backend": "cloudflare"}
            with patch.object(visuals, "generate_image", return_value=None):
                with self.assertRaisesRegex(RuntimeError, "Refusing to render or publish"):
                    visuals.prepare_ai_image(
                        cfg, "a subject in a room", 0, reel="safety-test"
                    )

    def test_health_skips_voice_probe_when_image_probe_fails(self):
        cfg = {"captions.enabled": False, "visuals.provider": "ai_cartoon"}
        failed_image = health.Check("images", "provider", False, "quota exhausted")
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(
                health, "_timed",
                side_effect=lambda group, label, _fn: health.Check(group, label, True, "ok"),
            ), patch.object(health, "_image_checks", return_value=[failed_image]), \
                 patch.object(health, "_voice_check") as voice_probe:
                checks = health.check(cfg, tmp=Path(tmp))
            voice_probe.assert_not_called()
            self.assertTrue(any(not item.ok for item in checks))

    def test_publish_ledger_persists_slot_and_exact_utc_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "published.json"
            with patch.object(ledger, "_path", return_value=path):
                ledger.add(
                    "slot-test",
                    title="Slot test",
                    schedule_slot_ist="02:00",
                )
                entry = ledger.entries()[0]
            self.assertEqual(entry["schedule_slot_ist"], "02:00")
            self.assertTrue(entry["published_at_utc"])
            self.assertRegex(entry["published_at_utc"], r"Z$|\+00:00$")

    def test_health_probe_does_not_mark_procedural_fallback_healthy(self):
        def unavailable(_cfg, _prompt, _seed, _dest):
            return None

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(visuals, "backend_order", return_value=[unavailable]), \
                 patch.object(visuals, "_backend_name", return_value="test provider"), \
                 patch.object(visuals, "_backend_hint", return_value="provider unavailable"):
                results = visuals.probe({}, Path(tmp))
            self.assertTrue(results)
            self.assertFalse(any(ok for _, ok, _ in results))
            self.assertFalse(any(name == "procedural fallback" for name, _, _ in results))


if __name__ == "__main__":
    unittest.main()
