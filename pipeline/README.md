# reelforge

Faceless short-form video factory. Script → voice → visuals → captions → 1080×1920 MP4,
then publish to YouTube Shorts and Instagram Reels.

Everything runs on your machine. The only recurring cost is $0; the only thing you
buy is your own time.

```
config/topics.yaml ──┐
                     ├─ ollama ──> script.json
config/channel.yaml ─┘                 │
                                      ├─ edge-tts ──> audio + word timings
                                      ├─ ffmpeg   ──> 1080x1920 b-roll per scene
                                      └─ Pillow   ──> caption cards
                                                     │
                              ffmpeg concat + overlay + ducked music + loudnorm
                                                     │
                                              out/<reel>.mp4
                                                     │
                              ┌──────────────────────┴───────────────────┐
                        YouTube Data API                       Instagram Graph API
```

## Quick start

```bash
./scripts/setup.sh          # venv + editable install
cp .env.example .env        # fill in later, stage by stage
reelforge doctor            # what works, what is missing
reelforge health            # call every model once, then decide
reelforge plan              # print the next script, render nothing
reelforge render --count 1  # build a reel
reelforge render --format video --count 1   # build a landscape long-form video
reelforge list              # recent reels + where they were published
open out/*.mp4
```

## The five stages

| Stage | Tool | Cost | Notes |
|---|---|---|---|
| Script | Ollama (`qwen2.5:7b-instruct`) | $0 | Falls back to the hand-written beat sheet in `topics.yaml` when Ollama is down or the script fails validation |
| Voice | `edge-tts` | $0 | Returns exact word boundaries → no ASR alignment step needed |
| Visuals | ffmpeg `gradients` / Pexels / local | $0 | `procedural` needs no keys; `pexels` needs a free key |
| Render | ffmpeg + Pillow | $0 | 1080×1920, H.264 High, yuv420p, 30 fps, AAC 48 kHz |
| Publish | YouTube Data API v3, Instagram Graph API | $0 | Quota-limited, not money-limited |

Typical render: **~3.5 minutes** for a 32 s / 12-scene reel on an M4 Pro.
Measured breakdown, which is where the tuning effort went:

| Stage | Time | Note |
|---|---|---|
| script (qwen2.5:7b) | 35–70 s | 2 attempts when the first is short |
| voice (12 scenes) | 60–90 s | `edge-tts` rate-limits; ~40% of calls need a retry |
| visuals | 5–8 s | was ~110 s before removing the temporal `noise` filter |
| assemble + captions | ~1 s | concat is stream-copy; captions are Pillow |
| final encode | 35–55 s | one x264 pass, ~25–35 overlays |
| **total** | **~3.5 min** | a 7-scene reel was ~1.5 min |

The two slow stages are both bounded by things you cannot tune away: the local
model's tokens per second, and the TTS endpoint's rate limit.

## Configuration

One file, `config/channel.yaml`. The fields that matter:

```yaml
lens / audience / tone     # what the channel is; feeds the script prompt
script.min_scenes          # 13-14 scenes of 8-14 words ≈ 50 s
voice.engine               # edge (default) | kokoro (Apache-2.0, clean rights)
voice.name                 # en-US-AndrewNeural, en-IN-PrabhatNeural, ...
visuals.provider           # procedural | pexels | local
captions.mode              # auto | ass | png
audio.target_lufs          # -16; both platforms normalise, quiet loses
publish.youtube.privacy    # public | unlisted | private
```

`config/topics.yaml` is the queue. One reel per entry, in order, never repeated
(tracked in `work/reelforge.db`). Add topics; the `beats` list is the offline
fallback and is used verbatim, so write it well.

### When the queue runs out

The channel does not stop when `topics.yaml` is exhausted. `config/topic-bank.yaml`
is a second, machine-composed source: five themes (readiness, permission,
restart, feedback, asking), each given a subject and nine ordered steps, with the
title, hook, tension, payoff and call to action rotating by UTC date. The composed
topic is appended to `config/topics-generated.yaml` and committed by
`scripts/record_ledger.sh` in the same push as the ledger — so the channel stays
auditable, and a composed reel that was wrong can be edited afterwards.

Three things it will not do: invent text (every sentence in the bank is written by
a person), skip the script gates (it runs `llm._problems`, the same unverifiable-
number and banned-phrase checks a hand-written beat sheet faces), or repeat a
title (it is checked against every topic file and the ledger before a single
image is generated).

```bash
./reelforge topics --check   # validate the bank after editing it
./reelforge topics --next    # what it would publish tonight, and how long it runs
```

Set `script.max_generated_per_run: 0` (or pass `--no-generate`) to go back to
failing the run when the queue is empty — a red run is the reminder that the
written queue needs feeding. The bank is finite: 25 titles today, and when they
are used it fails loudly and names the file to extend.

## Formats

One pipeline, two builds. A format is only the difference that matters — aspect,
script length, caption kind, whether a thumbnail is published — and it is data in
`config/channel.yaml` under `formats:`:

| | `reel` | `video` |
|---|---|---|
| shape | 1080×1920, ~50 s | **1920×1080, ~2.5 min** |
| scenes | 13 | 34–40 |
| captions | per-phrase PNG cards / ASS karaoke | **soft SRT track** (indexable, free) |
| queue | `config/topics.yaml` + composed bank | **`config/topics-video.yaml`** |
| thumbnail | none | **1280×720, set on upload** |
| workflow | `reel.yml` (six daily IST slots) | **none — built locally** (see `videos/` for the separate long-form toolchain) |

Long-form does not reuse the reel's PNG caption cards: a few hundred Pillow cards
cost minutes of render for something that looks worse than a subtitle track, and
YouTube indexes an SRT as your captions. It also does not reuse the composed topic
bank — three 13-beat shorts stapled together is reused content, not a long-form
script — so a video queue is written by hand and the build refuses `--format video`
with an empty queue rather than composing one.

Both builds share the ledger, the sqlite store, the image cache and the publish
path. The reel workflow deliberately has no `--once-per-day` guard: each of its
six scheduled slots is an independent publishing opportunity. There is no
scheduled workflow for the `reelforge` video format - the old `video.yml` was
deleted in `a9624a4` and long-form is a manual, local build. (`videos/` is a
separate first-video toolchain with its own `long-form-video.yml`; it does not
use this pipeline.) YouTube's 1,600 quota units per upload still cap a project at
roughly six uploads per quota-reset window.

```bash
./reelforge render --format video --count 1      # build one, locally
./reelforge run --format video --count 1 --publish
PYTHONPATH=src python scripts/cloud_run.py --format video --count 1 --build-only
```

## Visual providers

| provider | needs | when |
|---|---|---|
| `ai_cartoon` | `pip install -r requirements-ai.txt` (local SD) | default; AI illustrations, animated with zoom/pan |
| `procedural` | nothing | zero-dependency fallback; looks identical across videos |
| `pexels` | `PEXELS_API_KEY` (free, 200 req/h) | real licensed b-roll |
| `local` | files in `assets/broll/` | your own footage |

### AI illustrations

`ai_cartoon` runs **local** Stable Diffusion (`stabilityai/sdxl-turbo`, ~6.9 GB,
downloaded once) on Apple Silicon MPS. Free, offline, no rate limit, ~2–5 s per
image. Swap `visuals.local_model` for `Lykon/dreamshaper-8-lcm` (~4 GB, SD1.5,
faster, more illustration-like) if disk is tight.

`visuals.ai_backend: pollinations` uses the hosted free tier instead. Do not rely
on it: measured in Nov 2026, `model=flux` returns HTTP 402 and `model=sana` is
throttled such that **1 of 5 requests succeeded**, each failure taking ~40 s.
It is wired as a secondary attempt, not the default.

Every illustration is cached in `assets/cache/ai/<reel>--<seed>.jpg`, where the
seed is a hash of **(reel id, visual_query, scene index)**. Re-rendering the same
reel costs no generation time, and no two reels can share a picture: without the
reel id in the key the cache was a channel-wide pool, and the quota fallback then
filled stalled scenes with any image it found — which is how three reels built in
one sitting shipped the same pictures.

In GitHub Actions, this directory is restored from and saved to the repository's
Actions cache (it is intentionally git-ignored, not committed to the source repo).
The workflow reports the restored image count and size before rendering, and the
renderer logs an explicit `AI cache HIT` or `AI cache MISS` for each scene.
A cache hit reuses the original image without calling Cloudflare Workers AI; a
new topic/visual query still needs one fresh image generation the first time.
If every configured AI image provider fails for a scene, the build stops before
voice synthesis and refuses to render or publish a visual-less reel. It does not
borrow another scene's image or silently substitute a gradient.

### Animation

`visuals.animate: true` applies a different slow motion to each scene — push in,
pull out, pan left, pan right, cycled. Static stills in sequence read as a
slideshow; alternating motion is what makes it read as video.

Pexels is the one to switch to before publishing anything real. Procedural
gradients across 50 reels is exactly the "mass-produced low-value" pattern that
platforms demote.

## Music

Drop `.mp3`/`.wav`/`.m4a` files into `assets/music/` and the first one is used,
ducked under the voice with a sidechain compressor. With an empty folder the
pipeline synthesises a quiet pad so previews are not silent — that is a
placeholder, not music. Use material you actually have the right to publish
(YouTube Audio Library, Pixabay Music, or a licence you bought).

## Publishing

### YouTube Shorts

1. Google Cloud Console → new project → enable **YouTube Data API v3**
2. OAuth consent screen → **External** → add yourself as a test user
3. **Publish the app** ("In production"). Unverified is fine for your own
   channel. *If you leave it in Testing, the refresh token expires every 7 days
   and the nightly job starts failing silently.*
4. Credentials → OAuth client ID → **Desktop app** → download JSON →
   `secrets/yt_client_secret.json`
5. `reelforge publish <reel_id> --yes` — first run opens a browser once and
   caches `secrets/yt_token.json`

A vertical video under 60 s is picked up as a Short automatically. Keep
`#Shorts` in the description as a belt-and-braces signal.

Quota: `videos.insert` costs **1,600 units** of a 10,000/day default budget, so
**~6 uploads/day**, resetting midnight Pacific.

On the audit question: the widely repeated rule is that uploads from an
unaudited project are forced **private**. Our first upload from a fresh project
came out **public**, so do not assume it either way — check the video's status
after uploading instead of planning around it. If it does land private, request
the API audit once from the API console.

### Meta: Instagram Reels + Facebook Reels

Both come from **one Meta app** and **one Facebook Page**. Instagram needs the
Page linked to a Business/Creator account; Facebook Reels needs the Page itself.

1. Convert Instagram to **Business or Creator**, then link it to a Facebook Page
   (Instagram app → Settings → Business tools).
2. [developers.facebook.com](https://developers.facebook.com) → **Create app** →
   type **Business** → add the **Instagram** product.
3. Open the app → **App roles** → add your own account as an **Administrator**
   (already true if you created it). You do *not* need App Review for publishing
   to accounts that hold a role on the app.
4. Open **Graph API Explorer**, select your app, and request:
   `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`,
   `publish_video`, `instagram_basic`, `instagram_content_publish`.
   Generate a **user** access token.
5. Derive everything else from that token:

   ```bash
   # put META_APP_ID / META_APP_SECRET (App settings > Basic) in .env first,
   # otherwise the token stays short-lived (1 hour instead of 60 days)
   python scripts/meta_setup.py <USER_ACCESS_TOKEN>
   ```

   It prints `FB_PAGE_ID`, `FB_PAGE_TOKEN`, `IG_USER_ID`, `IG_ACCESS_TOKEN`.
   The Page token does not expire when derived from a long-lived user token.

6. Instagram still needs the MP4 at a **public URL** — it fetches the file, it
   does not accept an upload. Free option: Cloudflare **R2** (10 GB, zero
   egress), enable a public `r2.dev` URL, then set `IG_HOST=r2` plus the
   `R2_*` variables. `IG_HOST=gh_release` uses a GitHub release asset instead.
   **Facebook Reels does not need this** — it takes the bytes directly.

Rate limits: Instagram 25 API-published posts per rolling 24 h; Facebook Reels
are generous by comparison. Reel limits for both: 9:16, 3–90 s, ≤ 1 GB.

### Publish

```bash
reelforge publish <reel_id>                    # dry run, lists what would go where
reelforge publish <reel_id> --yes              # publish to all three
reelforge publish <reel_id> --platforms youtube --yes
```

Per-platform text is generated separately (`src/reelforge/meta.py`): YouTube gets
a title, tags and `#Shorts`; Instagram and Facebook get captions with their own
hashtag mixes. Cross-posting the same file is fine; cross-posting identical text
is not.

Re-running a publish is safe: each platform is recorded in `publications`, and
an already-published platform is skipped rather than posted twice. A platform
that fails does not stop the others — the summary reports which succeeded.

Before any upload, `publish()` checks the file itself — aspect, codec, pixel
format, frame rate, audio and duration, from `reelforge/spec.py` — and refuses
rather than uploading something a platform would reject or silently reshape. It
is the same check `reelforge verify <reel_id>` prints, so a file that passes the
manual look cannot fail the automated one. Loudness is measured by `verify` only:
both platforms normalise on ingest, so a few LUFS out is worth knowing and not
worth refusing a night's upload over.

## Scheduling (single source of truth)

GitHub Actions is the **only supported unattended scheduler**. The reel workflow
publishes one reel per slot, in Indian Standard Time (IST):

| Slot (IST) | Slot (UTC) |
|---|---|
| 02:00 | 20:30 (previous day) |
| 06:00 | 00:30 |
| 10:00 | 04:30 |
| 14:00 | 08:30 |
| 18:00 | 12:30 |
| 22:00 | 16:30 |

The six slots fall in one YouTube quota day (which resets 12:30 IST): 14:00,
18:00, 22:00, 02:00, 06:00, 10:00 - six uploads, in that order.

The five-minute workflow watchdog checks the durable IST ledger and claims the
slot that is due. A slot is publishable **only until the next slot starts**: if
it cannot publish in its four-hour window it is abandoned, not published late.
That is deliberate - six slots a day is exactly YouTube's default six-upload
daily cap (6 x 1,600 = 9,600 of 10,000 units, resetting 12:30 IST), so draining a
backlog would spend the day's quota in an hour and fail the rest of the day.
Publisher runs are serialised, and the publisher re-derives the slot after
winning the lock, so a queued or late run claims nothing twice.

Two honest limits. GitHub's scheduler is best-effort: the watchdog polls every
five minutes and a delayed event only widens that gap, but it cannot promise the
reel goes up at 06:00:00 - it starts publishing at the slot and lands a few
minutes later, plus the build time. And with six uploads against a six-upload
cap there is no headroom: one extra upload on any quota day (a duplicate from a
manual publish, a retry after a lost ledger push) makes the last slot of that day
fail on `quotaExceeded`. Analyse actual publish timestamps, not the intended slot.

If a tighter-to-the-minute guarantee matters more than six a day, use five slots.

If an older macOS LaunchAgent was installed before this change, run this once
from the pipeline directory on that Mac:

```bash
bash scripts/remove_legacy_scheduler.sh
```

The old `schedule.sh` and `daily.sh` launchd scheduler have been removed.

## Traps this pipeline already handles

| Trap | What happens | Handled by |
|---|---|---|
| SDXL at 832×1216 on MPS | **110 s/image** vs 1.4 s at 512×768 — a memory cliff, not a slope | default is 512×768 + Lanczos upscale; see `visuals.ai_width` |
| Width/height not divisible by 8 | `ValueError: height and width have to be divisible by 8` | snapped to multiples of 8 before inference |
| Several reels requesting TTS at once | a hung request blocks the whole reel (observed: 13 min on one scene) | 70 s hard timeout per attempt, 6 retries |
| Fresh YouTube upload shows "Your browser can't play this video" | looks like a codec fault; it is transcoding - no playable stream exists yet | wait a few minutes; use `/watch?v=` while `/shorts/` lags |
| Voice change silently changes reel length | 10 scenes at 2.13 wps (Prabhat) runs ~51 s; the same script at 2.90 wps (Andrew) runs ~35 s | recalibrate `script.words_per_second` whenever `voice.name` changes |
| `edge-tts` rate-limits ~40% of calls | `NoAudioReceived` | 6 jittered retries + 0.45 s gap between scenes |
| `edge-tts` defaults to **SentenceBoundary** | captions would be per-sentence, silently | `boundary="WordBoundary"` passed explicitly |
| No word boundaries returned | captions would fail the reel | falls back to even spacing across real duration |
| Homebrew ffmpeg 8 has **no libass/freetype** | `ass`, `subtitles`, `drawtext` do not exist | captions rendered as PNG cards with Pillow |
| A 3B model invents statistics | "for every 3 late payments…" | validator + one corrective retry + beat-sheet fallback |
| Music louder than the voice | dialogue unintelligible | sidechain ducking + loudnorm to −16 LUFS |
| Duplicate posting on retry | same reel published twice | `publications` table is checked first |
| Hosted image API throttled | 4 of 5 requests fail, 40 s each | local diffusion is the default backend |
| Turbo checkpoints look washed out | grey, flat images | `guidance_scale=0.0`, 1–4 steps, as the checkpoints require |
| A file at the wrong shape or length | the platform rejects or reshapes it, and an upload cannot be edited in place | `reelforge/spec.py`, called by `publish()` and `verify` |
| A corrupt committed ledger | reads as "nothing was ever published", so the next run re-uploads | `ledger._read()` refuses instead of returning empty |
| A build that dies at scene 9 | local sqlite marked the topic used, so `render` skipped it forever | the topic is marked used only after the MP4 exists |

## Batch mode

```bash
PYTHONPATH=src .venv/bin/python scripts/batch.py <topic-id> <topic-id> ... --jobs 3
```

Two phases, because they need opposite things:

- **Phase A** loads the diffusion model once and generates every image for every
  reel into `assets/cache/ai/`. Measured: **50 images in 84 s** (1.4 s each once
  the pipeline is warm).
- **Phase B** runs each reel as a separate process, `--jobs` at a time. Every
  image is now a cache hit, so *no* render process needs the GPU — that is what
  makes parallel rendering safe with 24 GB of unified memory.

Keep `--jobs` at 3 or below: `edge-tts` degrades badly under concurrency, and a
hung request used to stall a whole reel.

Measured end-to-end: **5 reels (10 scenes each, ~35 s) in ~19 minutes**, versus
~20 minutes for a single reel before the resolution fix.

## Running it in the cloud, for free

The problem with scheduling this on a laptop: `launchd` does not fire if the Mac
is asleep, and a closed laptop is a channel that silently stops posting.

The free answer is **GitHub Actions + Cloudflare Workers AI**. No VPS, no GPU, no
card, no machine at home.

| Piece | Service | Free allowance |
|---|---|---|
| Schedule + compute | GitHub Actions | unmetered **on public repos** |
| Images | Cloudflare Workers AI (`flux-1-schnell`) | 10,000 Neurons/day, no card (~200 images) |
| Voice | `edge-tts` | unlimited |
| Render | ffmpeg on the runner | CPU only, fine |
| Publish | YouTube + Meta APIs | 6 YT uploads/day, 25 IG posts/day |
| Instagram video host | GitHub **release asset** | no bucket needed |

### Why these specific services

- **Scheduled workflows only run on public repositories** on the GitHub Free plan.
  Private repos need Pro. This is the single most common reason a free CI
  schedule "just stops".
- **Gemini's image API has no free tier** (quota stays at 0 until paid), so Google
  is not an option for images even though you already have the account.
- **Instagram fetches the video from a URL.** A GitHub release asset serves that
  purpose, so R2 is optional rather than required.

### Setup

1. Repo must be **public**.
2. Add secrets (Settings → Secrets and variables → Actions):

   | Secret | From |
   |---|---|
   | `YT_CLIENT_SECRET_JSON` | the whole OAuth JSON, as one line |
   | `YT_TOKEN_JSON` | `secrets/yt_token.json` after one local authorise |
   | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Cloudflare dashboard |
   | `IG_USER_ID`, `IG_ACCESS_TOKEN`, `FB_PAGE_ID`, `FB_PAGE_TOKEN` | `scripts/meta_setup.py` |

3. **One flow, sequential and fail-fast.** The `reel` workflow builds a reel,
   publishes it, then takes the next, and stops dead at the first failure:

   ```
   build announcing-the-plan  -> publish  LOST
   STOPPED after 10 published. 11 reel(s) still queued.
   ```

   `count` defaults to `0` = keep going until something fails. Set `count: 1` to
   publish a single episode. The topic that failed stays out of the ledger, so
   the next run retries it.
4. **The ledger is written after every reel, not once per run.** `cloud_run.py
   --record` commits and pushes `state/published.json` immediately after each
   upload, and **stops the batch** if that push fails. The 16-17 Nov runs pushed
   once at the end; the push failed on a detached `actions/checkout` HEAD, so the
   ledger never landed and the next night re-uploaded the same three topics. One
   lost push now costs at most one duplicate, and the run turns red instead of
   finishing green with an untrue ledger. Publishing also asks the ledger before
   uploading (bypass on purpose with `reelforge publish <reel> --force`), so a
   fresh checkout cannot re-upload something another machine already published.
5. **The channel itself is the last word.** Before a YouTube upload,
   `publish.youtube.channel_id` is used to read
   `youtube.com/feeds/videos.xml` and compare titles. Zero quota, no OAuth scope,
   no auth. This is the only check that survives a ledger which is wrong for a
   reason outside this code - a manual upload in Studio, or a push that lost
   after the video went live. The feed covers the last 15 uploads; the ledger
   covers everything older. If the feed cannot be read after three attempts the
   upload is **refused** and the run goes red: a missed night is recoverable, a
   second copy on the channel is not. `--force` is the human override.
6. The reel workflow now has six daily schedules at 02:00, 06:00, 10:00, 14:00, 18:00 and 22:00 IST (see the scheduling table above). Each schedule
   requests one reel and records its intended slot. There is no scheduled workflow
   for the `reelforge` video format. GitHub scheduling is best-effort, so analyse actual
   publish timestamps rather than assuming a cron fires at the exact minute.
7. **Every run ends by reconciling the ledger with the channel.**
   `scripts/check_channel.py` reads the feed, maps each video back to a ledger
   topic, and fails the run if a *reels* title is live without a ledger entry -
   the exact state that produced the 16 Nov duplicates. A title this project
   never wrote (the independent long-form videos in `videos/`) is reported as a
   note, not drift. It also
   reports titles that exist twice on the channel, and ledger topics with no
   video on the channel (deleted or unlisted: five mythology reels are in that
   state as of 18 Nov). Run it by hand any time:
   `cd pipeline && PYTHONPATH=src python scripts/check_channel.py`.

### What changes in the cloud

- **No LLM** — `script.mode: beats`, so scripts come from `config/topics.yaml`.
  Write them in batches; that part is still yours.
- **No sqlite** — the runner is wiped each time, so "what has been published"
  lives in `state/published.json`, committed back by the workflow.
- **Image cache, keyed per reel** — scene images are named by a hash of
  (reel id, visual_query, scene index), so a scene that was rendered once is free
  to rebuild *for that reel* and cannot be reused by another one. The workflow
  restores the newest `ai-` snapshot and always writes a new one, including on a
  failed run, so a retry resumes instead of paying ~580 Neurons again. (The key
  used to be the topics.yaml hash alone, constant for weeks: actions/cache skips
  the save on an exact hit, so new scenes were generated and never stored. That
  is what exhausted the daily budget on 17-18 Nov. The key then became
  (visual_query, scene index) alone, which fixed the budget and quietly made the
  cache a channel-wide pool — with quota-fallback borrowing on top, three reels
  built in one sitting shipped the same pictures. The reel id closes both.)
- **A live gate before the first scene** — `scripts/cloud_run.py` calls
  `reelforge.health` before building: one real request per model and resource
  (Cloudflare image, TTS engine, ffmpeg encode, font, music bed, disk, and the
  topic source), about ten seconds and ~45 neurons. A quota-exhausted backend or
  a throttled voice endpoint fails the run immediately instead of at scene 9 of
  13. `reelforge doctor` still answers the cheaper question: is it installed.
- **Runtime topics** — when the written queue is empty, one topic is composed
  from `config/topic-bank.yaml` and appended to `config/topics-generated.yaml`,
  which the ledger push commits. The build then treats it like any other topic;
  nothing downstream knows or cares where the words came from.

### The catch that matters

In **Testing** mode the Google refresh token expires every **7 days**, so an
unattended job fails weekly and you would not notice. Moving the OAuth app to
**production** is no longer cosmetic — it is a precondition for this design.

Also: GitHub disables scheduled workflows after **60 days** of repository
inactivity. The ledger commit each run is what keeps it alive.

## Layout

```
src/reelforge/
  config.py       YAML + .env
  state.py        sqlite ledger (reels, publications, topics, visual reuse)
  llm.py          Ollama call, validation, beat-sheet fallback
  voice.py        edge-tts / kokoro, word boundaries, retries
  visuals.py      procedural / pexels / local → 1080x1920 scene mp4
  captions.py     ASS karaoke (only with libass)
  captions_png.py Pillow caption cards (works on any ffmpeg)
  render.py       per-scene parts, concat, overlay, mix, loudnorm
  meta.py         per-platform titles / descriptions / hashtags
  spec.py         platform spec: the gate publish() applies, printed by verify
  pipeline.py     the six steps
  publish/        youtube.py, instagram.py, host (r2 / gh_release)
work/<reel>/      intermediates, kept for debugging
out/<reel>.mp4    the deliverable
out/<reel>.json   script + per-scene timings, for review
```
