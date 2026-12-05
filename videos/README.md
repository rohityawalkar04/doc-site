# Independent long-form video pipeline

At the repository root, the existing Reels implementation in `pipeline/`
and this long-form Video implementation in `videos/` are sibling directories.
The names are intentionally left stable: the six existing Reels schedulers and
their path references must not be disrupted by a cosmetic folder rename.

This module is isolated from `pipeline/` (Reels). It owns its own topic bank,
assets, rendering, validation and publishing code. It does not import or modify
the Reels pipeline, its state, caches, credentials, scheduler or workflow.

## Current static-image build

The first long-form video is **Why You Feel Lost Even When Everything Seems Fine**
(English, 3–5 minutes, 16:9).

The manual workflow is `.github/workflows/long-form-video.yml`. Select the
`video-isolation-poc` branch in GitHub Actions and run **Independent long-form
video build and publish**.

The build currently uses:

- Seven original, locally drawn cinematic illustrations generated with Pillow.
  They are stylized illustrations, not photorealistic AI images or stock photos.
- Offline English narration using eSpeak NG on the GitHub-hosted Ubuntu runner.
- Captions generated from the narration text and a scene timeline matched to
  the measured narration duration.
- FFmpeg rendering to 1920x1080, 30 fps, H.264/AAC MP4.
- A final technical QA gate for duration, resolution and frame rate.

No LTX weights, image-generation model weights, cloud image API, paid API,
stock-photo download or Mac self-hosted runner is needed for this static build.
GitHub-hosted runner package downloads happen on GitHub's machines, not over
the user's mobile data connection.

**Quality limitation:** eSpeak NG is a clearly synthetic voice, and the images
are designed illustrations. This is a low-download, end-to-end engineering
baseline, not yet the final cinematic quality bar. Listen to the full narration
and inspect the complete MP4 before making it public. The current build does
not add background music; no unlicensed track is silently substituted.

CI syntax-checks the generator, renderer and uploader modules, runs the existing renderer unit tests, and validates the Video/Reels boundary. These checks do not execute model inference.

## Build and publish safety

- The workflow is manual only; there is no schedule and no automatic publish.
- `publish` defaults to `false`; the MP4 and QA report are saved as a workflow
  artifact for review.
- To enable upload, configure three **separate** repository secrets:
  `VIDEO_YOUTUBE_CLIENT_ID`, `VIDEO_YOUTUBE_CLIENT_SECRET`, and
  `VIDEO_YOUTUBE_REFRESH_TOKEN`. Do not copy, rename or modify any Reels
  secrets.
- The uploader checks that the authenticated channel title contains
  `Gita & Grit` before attempting an upload.
- Visibility defaults to `unlisted`; selecting `public` is an explicit
  publishing decision at workflow dispatch.
- The uploader is resumable and reports the resulting YouTube URL.
- The workflow uses its own concurrency group and does not invoke the Reels
  workflow or touch its publishing ledger.

## Monday: motion-generation qualification

LTX-2.3 MLX int4 remains a separate qualification candidate. Do not download
its model weights on mobile data. On Wi-Fi, first inspect the exact model pack,
disk requirement, resumable download behavior and license, then benchmark on
the M4. Do not merge motion generation into this pipeline until the benchmark
and human visual QA pass.

## Existing research

- `content/first-video-script.md`: narration script.
- `config/first-video-storyboard.yaml`: scene brief and prompts.
- `motion/README.md`: LTX-2.3 motion qualification notes.
- `benchmarks/`: isolated model benchmark scripts.
