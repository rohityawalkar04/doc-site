# Isolated Cartoon Story Reel Pipeline

This is a standalone, manually triggered 3D cartoon story pipeline. It does not import, modify, or publish through the existing ReelForge, English, or Hindi pipelines.

## Trial contract
- English only; 40–45 seconds; vertical 9:16 output.
- Blender-generated scene animation, with a distinct visual beat for each narration segment.
- Articulated stylized characters, story props, camera reframing, and timed captions.
- Zero paid APIs; Edge TTS is used as a no-key narration backend.
- Manual GitHub Actions dispatch and artifact download only; no automatic publishing.
- All code, assets, outputs, and caches remain isolated under `cartoon_story/`.

## Rendering and performance
The renderer produces 8 fps animated 3D frames at 480×854, then FFmpeg upscales and encodes a 12 fps, 720×1280 MP4. This is a quality/performance compromise for free GitHub-hosted runners, not Pixar-level production. The first run must be reviewed for render time, character quality, motion continuity, captions, and audio sync.

## Local run
Install Blender, FFmpeg (including libass for subtitles), and Python 3.11+:
```bash
python -m pip install -r requirements-cartoon.txt
python cartoon_story/scripts/run_pipeline.py --language en --output cartoon_story/output
```
