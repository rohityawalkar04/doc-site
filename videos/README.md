# Independent long-form video pipeline

This module is separate from `pipeline/` (Reels). It owns its configuration,
topic queue, model dependencies, benchmark reports, build artifacts, cache and
future publishing state.

## Isolation contract

- No imports from `pipeline/src/reelforge`.
- No reads or writes under `pipeline/state`, `pipeline/assets`, or `pipeline/out`.
- No Reels secrets, Cloudflare credentials, cache keys, concurrency groups or publishing ledger.
- No scheduled triggers and no publishing in this phase.
- Benchmark failures fail closed; no procedural/stock fallback is silently substituted.

## Model qualification stage

The first CI workflow benchmarks two local open-weight candidates:

- **Image:** Udgam Labs Chitra Tiny (Apache-2.0; 256×256). Its published evaluation
  reports weaker object/position/counting fidelity than Stable Diffusion 1.5.
  Candidate only; not approved for production.
- **Voice:** Kokoro-82M (Apache-2.0), American-English male voice.

The workflow runs manually on clean GitHub-hosted CPU runners, uses no secrets,
and never uploads to YouTube. It records inference time, runtime metadata and
raw samples. CI measurements and human review decide whether either model is
suitable.

## Release gates

1. Review the benchmark report and listen/view unprocessed samples.
2. Approve or reject each model against quality, licensing, runtime and memory.
3. Implement the 16:9 renderer and QA gates using only approved model adapters.
4. Build and inspect one 3–5 minute MP4 as an artifact.
5. Test simultaneous Reels + video builds for filesystem/cache/state isolation.
6. Add a separately authorized publisher only after build review.

There is intentionally no video scheduler or upload path until these gates pass.


## Current implementation status

- The Reels pipeline files are intentionally unchanged. This module does not import, read, or write anything under `pipeline/`.
- The first video script and seven-scene storyboard are drafts ready for narration and visual-model qualification.
- `render.py` is an asset-driven renderer, not an image generator. It requires a 3–5 minute scene timeline, a matching narration WAV, subtitles, and approved landscape images.
- The current Chitra Tiny benchmark is rejected for production because its 256×256 samples do not meet the visual brief. Kokoro's runtime is promising, but the voice sample still needs human listening review.
- A suitable image model must be benchmarked on the actual 16 GB Apple Silicon machine or another supported GPU before assets are generated. GitHub-hosted CPU runners are used for validation, not as the production image-generation host.
- No upload, scheduled video job, or change to Reels publishing has been made.
