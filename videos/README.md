# Independent long-form video pipeline

The existing Reels implementation in `pipeline/` and this long-form Video implementation in `videos/` are sibling modules. **Do not edit, import, schedule, or share state with the Reels pipeline.** The six Reels schedulers and their paths remain untouched.

## What it publishes

One **3-4 minute original motivational story** a day, in 16:9, from a bank of
written stories. **No mythology, scripture, deities or religious references** -
the stories are original, contemporary and secular, and `validate.py` is the place
to add a rule if that ever needs enforcing mechanically.

The story bank is `stories/<id>/story.yaml`. Each story owns its narration, its
palette and one illustration motif per scene:

```yaml
id: the-boat-builder
title: "One Plank a Day"
palette: ["#0d1a1c", "#2f4a44", "#d8b070"]
scenes:
  - narration: "There is a boat in the yard behind the house..."
    motif: river          # hills forest river lake city room road fire rain market field sky
    figure: standing      # optional: standing | walking | seated | none
```

Adding a story means adding a directory. Nothing else needs editing: the
scheduler picks the first story that has never been published, in directory
order.

## Schedule

| | |
|---|---|
| Slot | **23:00 IST**, every day |
| Window | 23:00 - 05:59 IST, then the slot is missed (it stops before the 06:00 reel) |
| Claim | recorded in `state/published.json`, committed by `record_state.sh` |
| Polling | `.github/workflows/long-form-schedule.yml`, every ten minutes |

A slot is publishable **only inside its window** and **only once**. A broken
build retries for that window and is then abandoned rather than repaid, so a bad
night cannot spend a following day's upload headroom.

## Independence, and its one limit

Independent by construction:

- its own code, state file, asset cache and workflow;
- its own Google Cloud project and OAuth client (`VIDEO_YOUTUBE_*`), so it spends
  none of the Reels project's 10,000 daily quota units;
- no image API at all - illustrations are drawn locally with Pillow, so it spends
  zero Cloudflare neurons;
- `validate.py` fails the build if this module ever references `reelforge`,
  `pipeline/state`, `pipeline/assets`, `YT_TOKEN_JSON` or the Cloudflare names.

The limit that cannot be separated: **the channel's own daily upload cap**. Six
reels plus this video is seven uploads on one channel. So the slot is after the
22:00 reel, `channel_headroom.py` counts the channel's last 24 hours from the
public feed and stands the video down when the day is already full, and a
`uploadLimitExceeded` response is recorded as `blocked` rather than retried. The
video can only ever lose its own place; it cannot take a reel's.

## Free tooling

- Pillow: original 16:9 illustrations, generated in the runner.
- Kokoro-82M: Apache-2.0 open-weight TTS, CPU inference.
- FFmpeg: Ken Burns motion, subtitles, loudness normalisation (-16 LUFS), encode, QA.
- GitHub Actions (public repository) for compute; artifacts for review.

No paid API, cloud inference, stock footage or GPU is involved.

## Publishing credentials

Only these three repository secrets, and never the Reels ones:

```
VIDEO_YOUTUBE_CLIENT_ID
VIDEO_YOUTUBE_CLIENT_SECRET
VIDEO_YOUTUBE_REFRESH_TOKEN
```

They must come from a **separate Google Cloud project** with the YouTube Data API
v3 enabled, otherwise the upload competes with the six reels for the same 10,000
units. Until they exist the scheduled workflow is a no-op: it prints a notice,
builds nothing and leaves the slot open, so it does not burn compute or loop red.

The uploader refuses to upload unless the authenticated channel title contains
`Gita & Grit`.

## Review before it goes public

The pipeline is now unattended, which removes the human gate the earlier version
had. Two things still make review cheap: every run uploads the MP4, the
thumbnail and the manifest as a workflow artifact (7 days), and a manual dispatch
with `publish=false` builds without uploading, so a story can be checked before
its night comes round.

## Honest limitations

The visuals are original illustrated artwork with Ken Burns motion, not generated
footage. Kokoro is more natural than eSpeak but still synthetic. Captions are
timed from narration duration and word count rather than forced alignment, so
check them on the artifact before relying on them.

## Commands

```bash
python videos/validate.py                         # stories, topics, isolation
python videos/schedule.py --json                  # is a slot due, and for which story
python videos/illustrate.py --story the-boat-builder
python videos/generate_narration.py --story the-boat-builder   # needs requirements-voice.txt
python videos/render.py --manifest config/the-boat-builder-manifest.json \
                        --output out/the-boat-builder.mp4
python videos/generate_thumbnail.py --story the-boat-builder
gh workflow run long-form-schedule.yml -f publish=false        # build for review
```

`long-form-video.yml` remains as the manual builder for the original single
video (`content/first-video-script.md`); it is not part of the schedule.
