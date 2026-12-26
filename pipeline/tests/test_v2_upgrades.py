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
        rate_climax, pitch_climax = voice._scene_prosody(cfg, 4, 8, "-10%", "-4Hz")
        self.assertEqual(rate_climax, "-12%")
        self.assertEqual(pitch_climax, "-5Hz")
        self.assertGreaterEqual(pipeline._scene_pause(cfg, 0, 8), 0.70)
        self.assertGreater(pipeline._scene_pause(cfg, 4, 8), pipeline._scene_pause(cfg, 0, 8))
        self.assertGreaterEqual(pipeline._scene_pause(cfg, 7, 8), 1.40)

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
            self.assertNotIn("\u2014", yt["title"] + yt["description"])


if __name__ == "__main__":
    unittest.main()
