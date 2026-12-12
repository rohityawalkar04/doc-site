# Isolated Cartoon Story Reel Pipeline

This directory is a standalone pipeline. It does not import from or modify the existing ReelForge/English/Hindi pipelines.

## Current implementation stage

The first implementation establishes a manually triggered, artifact-only CI path and an isolated 3D scene renderer. It is a technical pilot, not a claim of production-grade character animation. Rendering time and voice quality must be benchmarked before increasing visual complexity.

## Contract

- English only for the current trial-and-error phase.
- 40–45 seconds; vertical video.
- 3D cartoon characters, simple gestures, camera changes and scene lighting.
- Manual GitHub Actions dispatch only; no publishing integration.
- No paid APIs, no existing repository secrets, no existing pipeline imports.
- Generated English MP4 is uploaded as a workflow artifact.
- All outputs and caches are isolated under `cartoon_story/` and `cartoon-story-` artifact/cache names.

## Run locally (optional)

Install Blender, FFmpeg and Python 3.11+, then:

```bash
python -m pip install -r requirements-cartoon.txt
python cartoon_story/scripts/run_pipeline.py --language en --output cartoon_story/output
```

The runner uses Edge TTS as an optional no-key voice backend. Its availability, voice quality and commercial-use terms must be independently checked before monetized use. If unavailable, the build fails clearly rather than silently producing a silent reel.

## First pilot story

The bundled story is a short emotional story about a child who learns that a small act of kindness can change someone's day. Edit only the isolated JSON story file to change the script.

## Next gates

1. Benchmark the 40–45 second render on GitHub-hosted Ubuntu.
2. Review English narration delivery and pacing.
3. Review character continuity, gestures and emotional readability.
4. Only then expand the character rig, environments, and shot language.


The renderer now uses eight 3D story keyframes with FFmpeg camera motion instead of rendering every output frame in Blender.
