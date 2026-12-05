# AI motion engine (local-first)

This is an additive motion layer for the independent long-form video module.
It does not replace the existing renderer or image benchmark and does not
interact with the Reels pipeline.

## Hardware-aware model decision

The first local candidate is **LTX-2.3 MLX int4** through the community
`dgrauet/ltx-2-mlx` implementation. Its published model pack is approximately
12 GB and documents 16 GB+ Apple Silicon as the minimum for int4. Use a short,
low-resolution qualification clip first; do not assume that a 16 GB Mac can
render production-length clips reliably.

The model weights are governed by Lightricks' **LTX-2 Community License**, not
Apache-2.0 or MIT. The license grants royalty-free use below its stated
$10M annual-revenue threshold, subject to its use restrictions and terms.
Check the current agreement and the creator's applicable revenue/entity status
before monetized publication. The MLX implementation code is MIT. A model being
downloadable without a fee does not make its weights permissively open-source.

**Wan 2.2 TI2V-5B is not selected for this 16 GB machine**: current Apple
Silicon guidance describes 32 GB as the practical minimum for its standard
MLX setup. It remains a future candidate if hardware changes.

## Local qualification

Install and pin a reviewed release of the MLX implementation separately, then
run from the repository root:

```bash
python videos/benchmarks/macos_ltx_motion_benchmark.py \
  --image videos/benchmark-output/macos-zimage/zimage-sample-1.png
```

The benchmark runs two short 49-frame / 24-fps clips at 576x320:
- text-to-video: a human walking naturally through a rainy city street;
- image-to-video: animate the supplied Z-Image-Turbo reference image.

It records command/runtime versions, wall-clock time, output dimensions,
duration, file size, and available memory-pressure snapshots. It does not
download models, install software, call a cloud endpoint, or use credentials.
The CLI must already be installed and its model weights must already be
available locally. Output is written only under
`videos/benchmark-output/macos-ltx-motion/`.

A successful process is not a quality pass. Review both clips for realistic
human motion, temporal consistency, anatomy, camera stability, flicker,
identity drift, prompt adherence and artefacts. Record a human QA decision
before production use.

## Scene generation contract

The future scene planner may choose:
- `text_to_video` for scenes where the model should invent motion and action;
- `image_to_video` when character/composition continuity matters;
- `static_image` only as an explicit approved fallback.

No automatic paid API or cloud-GPU fallback is permitted. If the local model
fails, exceeds memory limits or produces unacceptable motion, fail that scene
with a clear diagnostic. The final FFmpeg renderer remains responsible for
assembling approved clips, voice, music and subtitles.

## Known constraints

- The benchmark is a short-clip feasibility test, not a 3–5 minute end-to-end
  performance claim.
- 16 GB is a tight memory budget; close GPU-heavy applications and monitor
  macOS memory pressure. A swap-heavy run may technically finish but is not
  considered production-ready.
- LTX-2.3's model license and acceptable-use restrictions must be respected.
- The current renderer still needs a separate clip-input path and clip-specific
  validation before generated motion clips can be used in a final MP4.
