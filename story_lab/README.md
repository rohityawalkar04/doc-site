# AI Storytelling Pilot (Isolated)

A standalone English-first cinematic Shorts builder. This pipeline remains independent of ReelForge, the existing cartoon-story workflow, and the long-form video pipeline.

## Pilot contract
- 45 seconds, vertical 9:16, 720x1280, 24 fps.
- Five AI-generated cinematic scene images with a repeated protagonist identity and a shared visual style.
- Slow camera movement and short cross-dissolves between scenes.
- Edge TTS narration with configurable rate/pitch, readable timed captions, and an original synthesized ambient music bed.
- Voice compression, audio limiting, H.264/AAC playback compatibility, and full-file decode validation.
- If AI image generation fails, the render stops instead of silently publishing primitive placeholder artwork.
- Uses the public Pollinations image endpoint without repository secrets. It is a free public service, not an uptime guarantee; rate limits or service changes can stop a render.
- Manual publishing only. No YouTube credentials, uploads, schedules, or publishing.
- MP4 is uploaded as a downloadable GitHub Actions artifact.

## Run locally
Install Python 3.11+, FFmpeg, then:
```bash
python -m pip install -r story_lab/requirements.txt
python story_lab/render_story.py --output story_lab/output
```

## Review criteria
A successful build is not automatically a successful story. Review character consistency (the image service cannot guarantee exact identity across independent generations), visual quality, story clarity, narration delivery, music level, caption timing, audio sync, and emotional payoff before publishing.
