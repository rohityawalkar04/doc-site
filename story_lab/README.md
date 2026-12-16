# AI Storytelling Pilot (Isolated)

A standalone English-first cinematic Shorts builder. This directory and its workflow are independent of ReelForge, the existing cartoon-story workflow, and the long-form video pipeline.

## Pilot contract
- 45 seconds, vertical 9:16, 720x1280, 12 fps.
- Five cinematic AI-generated scene images with a shared protagonist description.
- Gentle per-scene camera motion, Edge TTS narration, timed captions, and final audio/video validation.
- Uses the public Pollinations image endpoint without repository secrets. It is a free public service, not an uptime guarantee; rate limits or service changes can fail a render.
- Manual GitHub Actions trigger only. No YouTube credentials, uploads, schedules, or publishing.
- MP4 is uploaded as a downloadable workflow artifact.

## Run locally
Install Python 3.11+, FFmpeg, then:
```bash
python -m pip install -r story_lab/requirements.txt
python story_lab/render_story.py --output story_lab/output
```

## Review criteria
Check character consistency, image quality, story clarity, narration pronunciation, caption timing, audio sync, render duration, and whether the ending delivers a clear emotional payoff. A successful build is not automatically a successful story; review the MP4 before publishing.
