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

## Model qualification

### Image: Z-Image-Turbo on Apple Silicon

The first Chitra Tiny CI benchmark is rejected for production: its output was
256×256 and does not meet the cinematic 16:9 visual brief.

The next candidate is **Tongyi-MAI/Z-Image-Turbo**, using the MFLUX Apple MLX
implementation. The upstream model is Apache-2.0; MFLUX is MIT. Verify both
upstream licence files again before monetized release. This is a local model
benchmark, not a cloud service, and it does not use GitHub runner CPU for image
generation.

On the 16 GB M-series Mac, start with 8-bit quantization and 1280×720, 9 steps.
If memory pressure is high, retry at 4-bit; record that as a separate result.
The first run downloads model weights. Keep the model cache inside the video
module's own configured cache path; do not point it at Reels caches.

Install the runner and run:

```bash
uv tool install --upgrade mflux
python videos/benchmarks/macos_zimage_benchmark.py --quantize 8
```

Optional lower-memory attempt:

```bash
python videos/benchmarks/macos_zimage_benchmark.py --quantize 4
```

Outputs and a machine-readable report are written to
`videos/benchmark-output/macos-zimage/`. Inspect all three images for visual
quality, prompt fidelity, consistency, artefacts and suitability for a
monetized channel. A successful run is not automatic production approval.

### Motion: LTX-2.3 MLX int4 (qualification candidate)\n\nThe additive motion engine and local two-mode benchmark are documented in\n`motion/README.md`. It tests a short text-to-video human-motion clip and an\nimage-to-video clip at 576x320 / 24 fps using the `dgrauet/ltx-2.3-mlx-q4`\npack. The model is governed by Lightricks' LTX-2 Community License (not\nApache-2.0/MIT); review the current $10M annual-revenue threshold and all\nrestrictions before monetized use. The MLX runner code is MIT. Wan 2.2 TI2V-5B\nis deferred because its documented practical memory floor exceeds this 16 GB\nMac. No model is production-approved until the local benchmark and human QA pass.\n\nRun the motion benchmark only on the M4 Mac after separately installing and\nreviewing the MLX CLI and weights:\n\n```bash\npython videos/benchmarks/macos_ltx_motion_benchmark.py \\\n  --image videos/benchmark-output/macos-zimage/zimage-sample-1.png\n```\n\n### Voice: Kokoro-82M

Kokoro CPU inference is technically successful and fast enough to warrant
continued testing. Its sample still needs human listening approval for
pronunciation, pacing, emotional tone and consistency.

## Renderer and release gates

- `render.py` consumes explicit, pre-approved local assets only; it does not
  silently generate, download, or substitute visuals.
- It requires a 3–5 minute scene timeline, matching narration WAV, subtitles,
  and approved landscape images.
- The renderer validates final 1920×1080 output and duration.
- Before release, also review the entire MP4, subtitle timing, audio loudness,
  visual continuity, thumbnail and every asset's provenance/licence.
- No video scheduler or YouTube publisher is enabled until these gates pass.

## First-video draft

Topic: **Why You Feel Lost Even When Everything Seems Fine**.

The English narration script and seven-scene storyboard are in
`content/first-video-script.md` and `config/first-video-storyboard.yaml`.
No mythology or religious imagery is used.
