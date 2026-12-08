# Independent long-form video pipeline

The existing Reels implementation in `pipeline/` and this long-form Video implementation in `videos/` are sibling modules. **Do not edit, import, schedule, or share state with the Reels pipeline.** The six Reels schedulers and their paths remain untouched.

## Current free/open tooling

- Pillow: original 16:9 illustrated scenes generated locally in the GitHub Actions runner.
- Kokoro-82M: Apache-2.0 open-weight English TTS, run locally on the GitHub Actions CPU runner.
- eSpeak NG: installed as a phonemization/system dependency; it is not the primary narration voice.
- FFmpeg: scene motion, subtitles, audio normalization, MP4 encoding and technical QA.
- Python/PyYAML: topic, storyboard and manifest processing.
- GitHub Actions artifacts: downloadable review output (7-day retention).
- YouTube Data API: optional upload only, using the separate `VIDEO_YOUTUBE_*` secrets.

No paid API, cloud inference provider, stock footage service, Mac runner, or GPU model inference is required for this baseline. GitHub-hosted standard Linux runners provide CPU compute, not a general-purpose GPU; large text-to-video models are therefore not part of this free CI path.

## Audience-quality improvements in this branch

1. The first script now opens with a relatable scene, creates an emotional question, uses a clear three-part explanation, gives a practical exercise and ends with one memorable action.
2. Kokoro-82M replaces eSpeak as the primary voice. It is an 82M-parameter open-weight TTS model with Apache-2.0 weights and CPU inference support.
3. Every scene receives a restrained, alternating Ken Burns push/pull instead of remaining a still frame.
4. Captions are split into shorter phrases (up to eight words) for easier reading.
5. Voice audio is normalized toward -16 LUFS; optional background music is mixed quietly when an approved local music file is supplied in the manifest.
6. A 1280x720 high-contrast thumbnail is generated from the video's own original artwork.
7. The build checks 16:9 resolution, 30fps, audio presence and duration before creating the artifact.
8. Upload is opt-in and defaults to `false`; generated videos are review artifacts until explicitly approved.

## Current limitations (honest)

The visuals are original illustrated artwork, not photorealistic AI-generated footage. Ken Burns motion improves pacing but is not equivalent to generated character motion or real b-roll. Kokoro provides more natural speech than eSpeak but is still synthetic. Captions are estimated from narration duration and word count rather than forced-aligned to phonemes, so human review is still required. No background music is bundled; only add music with clear reuse rights.

## Run

Use the manual workflow **Independent long-form video build and publish**. Leave `publish=false` for the first run. Review the MP4, thumbnail, narration, captions and QA report before any public release.

To upload later, configure only the independent `VIDEO_YOUTUBE_CLIENT_ID`, `VIDEO_YOUTUBE_CLIENT_SECRET`, and `VIDEO_YOUTUBE_REFRESH_TOKEN` secrets. The uploader verifies the authenticated channel name before upload. Reels credentials are never reused.

## Project map

- `config/topics.yaml`: independent long-form topic bank.
- `config/first-video-storyboard.yaml`: scene-by-scene visual plan.
- `content/first-video-script.md`: voiceover script.
- `generate_static_assets.py`: offline scene illustrations.
- `generate_narration.py`: Kokoro narration, captions and scene manifest.
- `render.py`: animated scene rendering and final MP4.
- `generate_thumbnail.py`: YouTube thumbnail.
- `validate.py`: topic and Reels-isolation checks.
- `publish_youtube.py`: isolated optional uploader.
