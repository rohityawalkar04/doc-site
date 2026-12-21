# Isolated Cartoon Story Reel Pipeline

Standalone manually triggered 3D cartoon storytelling pipeline. It does not modify or publish through the regular English or Hindi ReelForge workflows.

## Current story: The Procrastination Trap
- English, 42 seconds, vertical 9:16.
- College student Aarav procrastinates, panics before an exam, then begins with one page and builds momentum.
- First line is a direct 2-second hook: "Your exam is tomorrow. And you haven't started."
- Eight animated story beats, Blender-rendered 3D frames, voice narration, timed captions.
- Edge TTS narration; no paid APIs or automatic publishing.
- Artifact is an MP4 for manual review and publishing.

## Rendering
Blender renders 480x854 at 8 fps; FFmpeg encodes 720x1280 at 12 fps. This is an intentionally lightweight free-runner compromise. Review motion, audio sync, captions and render time after the first run.

## Run locally
Install Blender, FFmpeg with libass, and Python 3.11+:
```bash
python -m pip install -r requirements-cartoon.txt
python cartoon_story/scripts/run_pipeline.py --language en --output cartoon_story/output
```
