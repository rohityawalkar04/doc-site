# 3D Cartoon Reel Pipeline

This is a dedicated workflow entry point for 3D character-led storytelling reels.
It is isolated from the scheduled English ReelForge and Hindi ReelForge workflows:
it has its own manual trigger, output folder, concurrency group and artifact name.

## First pilot

- Story: The Procrastination Trap (Aarav, a college student)
- Format: vertical 9:16, 40–45 seconds
- Visuals: Blender-rendered 3D scene animation (real rendered frames, not a static-image zoom)
- Audio: Edge TTS narration, timed captions and AAC audio mux
- Output: MP4 artifact for review

The first pilot intentionally uses the already-committed, tested Blender scene renderer
under `cartoon_story/` as a shared rendering engine. The wrapper and workflow are new;
the existing renderer, regular reel pipeline and Hindi pipeline are not modified.

## Run

GitHub → Actions → **3D Cartoon Reel (Isolated)** → Run workflow.

Download the `3d-cartoon-reel-<run-number>` artifact after the run completes.
Publishing is kept as a separate review step for this pilot; no video is uploaded
automatically. This avoids posting an unreviewed first render.

## Free-runner limits

GitHub-hosted Ubuntu runner, Blender + FFmpeg, Edge TTS, and Python dependencies.
The renderer currently produces a 720x1280 H.264 MP4 at 12 fps. A successful build
still needs human review for character motion, narration timing, sound quality and
visual continuity before publishing.
