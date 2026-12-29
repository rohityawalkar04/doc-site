"""Unit tests for V2.1 Gita & Grit upgrades: API duplicate guard, captions, prosody, and topics."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from reelforge import captions, config, llm, meta as meta_mod, pipeline, voice
from reelforge.publish import youtube


class YouTubeApiRecentVideosTests(unittest.TestCase):
    def test_recent_videos_prefers_authenticated_uploads_playlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            token = Path(tmp) / "yt_token.json"
            token.write_text('{"refresh_token": "x"}', encoding="utf-8")
            cfg = config.Config({"publish": {"youtube": {"channel_id": "UC1234567890"}}})
            cfg.path = lambda rel: token if "yt_token" in str(rel) else Path(tmp) / str(rel)

            mock_svc = MagicMock()
            mock_svc.playlistItems().list().execute.return_value = {
                "items": [
                    {
                        "snippet": {
                            "title": "Why Preparing Feels Safe (And Keeps You Stuck)",
                            "resourceId": {"videoId": "abc123XYZ"},
                        }
                    }
                ]
            }
            with patch.object(youtube, "_service", return_value=mock_svc), \
                 patch("urllib.request.urlopen") as mock_rss:
                videos = youtube.recent_videos(cfg)

            self.assertEqual(len(videos), 1)
            self.assertEqual(videos[0]["video_id"], "abc123XYZ")
            mock_rss.assert_not_called()

    def test_recent_videos_falls_back_to_rss_when_api_errors(self):
        cfg = config.Config({"publish": {"youtube": {"channel_id": "UC1234567890"}}})
        rss_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">'
            b'<entry><title>Fallback Title</title><yt:videoId>vid999</yt:videoId></entry>'
            b'</feed>'
        )

        class _Resp:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return rss_xml

        with patch.object(youtube, "_recent_videos_api", return_value=None), \
             patch("urllib.request.urlopen", return_value=_Resp()):
            videos = youtube.recent_videos(cfg, attempts=1)

        self.assertEqual(len(videos), 1)
        self.assertEqual(videos[0]["video_id"], "vid999")


class V2CaptionsAndProsodyTests(unittest.TestCase):
    def test_captions_include_brand_hook_banner_and_no_em_dashes(self):
        cfg = config.load()
        scenes = [
            {
                "offset": 0.0,
                "speech_offset": 0.45,
                "seconds": 3.4,
                "words": [
                    {"w": "Prepare", "start": 0.0, "end": 0.4},
                    {"w": "\u2014", "start": 0.4, "end": 0.5},
                    {"w": "now.", "start": 0.5, "end": 0.9},
                ],
            }
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out = captions.build(
                cfg, scenes, Path(tmp) / "captions.ass",
                hook_title="THE PREPARATION TRAP", total_seconds=35.0,
            )
            txt = out.read_text(encoding="utf-8")

        self.assertIn("GITA & GRIT", txt)
        self.assertIn("THE PREPARATION TRAP", txt)
        self.assertNotIn("\u2014", txt)
        self.assertNotIn("\u2013", txt)

    def test_dynamic_prosody_and_scene_pauses_slow_for_climax(self):
        cfg = config.load()
        self.assertEqual(float(cfg.get("audio.intro_pad", -1.0)), 0.0)
        rate_hook, pitch_hook = voice._scene_prosody(cfg, 0, 8, "-2%", "+0Hz")
        self.assertEqual(rate_hook, "-1%")
        self.assertEqual(pitch_hook, "+0Hz")
        rate_climax, pitch_climax = voice._scene_prosody(cfg, 4, 8, "-2%", "+0Hz")
        self.assertEqual(rate_climax, "-5%")
        self.assertEqual(pitch_climax, "-2Hz")
        self.assertGreater(voice._fal_minimax_speed(cfg, 0, 8), voice._fal_minimax_speed(cfg, 4, 8))
        self.assertAlmostEqual(pipeline._scene_pause(cfg, 0, 8), 0.30, places=2)
        self.assertGreater(pipeline._scene_pause(cfg, 3, 8), pipeline._scene_pause(cfg, 0, 8))
        self.assertGreaterEqual(pipeline._scene_pause(cfg, 7, 8), 0.40)

    def test_clause_aware_captions_avoid_hanging_function_words(self):
        words = [
            {"w": w, "start": i * 0.2, "end": (i + 1) * 0.2}
            for i, w in enumerate(["bow", "slipped", "from", "his", "grasp."])
        ]
        chunks = captions._chunks(words, max_words=3, max_chars=18)
        texts = [" ".join(w["w"] for w in c) for c in chunks]
        self.assertEqual(texts[0], "bow slipped")
        self.assertFalse(any(c[-1]["w"].lower() in {"from", "the", "its"} for c in chunks))

        # Regression test: chained function words like "Waiting to be chosen" must not leave "Waiting to".
        words2 = [
            {"w": w, "start": i * 0.2, "end": (i + 1) * 0.2}
            for i, w in enumerate(["Waiting", "to", "be", "chosen", "wastes", "years."])
        ]
        chunks2 = captions._chunks(words2, max_words=3, max_chars=18)
        self.assertFalse(any(c[-1]["w"].lower() in {"to", "be"} for c in chunks2))

        # Regression test: final short word ("you.") must stay attached rather than stranding "the world finds".
        words3 = [
            {"w": w, "start": i * 0.2, "end": (i + 1) * 0.2}
            for i, w in enumerate(["until", "the", "world", "finds", "you."])
        ]
        chunks3 = captions._chunks(words3, max_words=3, max_chars=18)
        self.assertFalse(any(" ".join(w["w"] for w in c).lower() == "the world finds" for c in chunks3))

    def test_style_prompt_includes_full_bleed_and_indian_iconography_guardrails(self):
        cfg = config.load()
        style = str(cfg.get("visuals.style_prompt", "")).lower()
        self.assertIn("photorealistic 35mm", style)
        self.assertIn("no white borders", style)
        self.assertIn("no western hats", style)
        self.assertIn("no feathered headdress", style)
        self.assertIn("no buddha statue", style)
        self.assertEqual(cfg.get("visuals.ai_motion_scenes"), [0])

    def test_v3_gemini_fal_backend_order_and_border_trimmer(self):
        from PIL import Image
        from reelforge import visuals

        cfg = config.Config({"visuals": {"ai_backend": "hybrid", "hero_image_scenes": [0]}})
        hero_order = visuals.backend_order(cfg, index=0)
        body_order = visuals.backend_order(cfg, index=2)
        probe_order = visuals.backend_order(cfg)
        self.assertEqual(hero_order[0], visuals._gen_replicate)
        self.assertEqual(body_order[0], visuals._gen_fal)
        self.assertEqual(probe_order[0], visuals._gen_fal)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "barred.jpg"
            # Build noisy center with uniform light-grey top & bottom bars (40px each).
            noise = Image.effect_noise((400, 620), 90).convert("RGB")
            canvas = Image.new("RGB", (400, 700), (140, 140, 140))
            canvas.paste(noise, (0, 40))
            canvas.save(p, format="JPEG", quality=95)
            visuals._trim_letterbox_bars(p)
            with Image.open(p) as trimmed:
                self.assertLess(trimmed.height, 640)

    def test_all_curated_gita_grit_topics_pass_editorial_gates(self):
        cfg = config.load()
        topics = [t for t in config.load_topics("reel") if str(t.get("id", "")).startswith("gita-")]
        self.assertGreaterEqual(len(topics), 10)
        for topic in topics:
            script = llm._normalise(llm._from_beats(topic), topic, cfg)
            blocking, _ = llm._problems(script, cfg)
            self.assertEqual(blocking, [], f"blocking issues in {topic['id']}: {blocking}")
            yt = meta_mod.youtube_meta(script)
            self.assertIn("#GitaAndGrit", yt["description"])
            self.assertIn("#Shorts", yt["title"])
            self.assertLessEqual(len(yt["title"]), 100)
            desc_hashtags = [w for w in yt["description"].split() if w.startswith("#")]
            self.assertGreaterEqual(len(desc_hashtags), 12)
            self.assertLessEqual(len(desc_hashtags), 15)
            tags_len = sum(len(t) for t in yt["tags"]) + max(0, len(yt["tags"]) - 1)
            self.assertGreaterEqual(tags_len, 350)
            self.assertLessEqual(tags_len, 490)
            self.assertNotIn("\u2014", yt["title"] + yt["description"])


if __name__ == "__main__":
    unittest.main()
