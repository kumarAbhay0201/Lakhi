# Video job pipeline: research and implementation plan

Status: **Phase 1 (foundation) is implemented on `dev`**: migration `0002`, job API, storage
helpers, maintenance sweeps and tests. The worker (FFmpeg, Whisper) and the frontend are not built.
Decisions so far: output is 9:16 at **1080x1920**, 30 fps; the inspiration video is accepted and
discarded in v1. Open: worker host, caption styles, data region, model tier.
Written 2026-12-13. Builds on [`DB-understadning.md`](DB-understadning.md) (schema and retention rules)
and the Neon setup that is now live (Postgres, Neon Auth, Object Storage).

## 1. What we are building

Sublimer takes 1 to 10 raw clips (plus an optional inspiration video) and returns
one finished, captioned video. The pricing page defines two features:

| Feature | Status on the site | Free | Pro | Needs |
| --- | --- | --- | --- | --- |
| Auto-caption (English, German, French, Spanish, Italian, Dutch) | Available now | 5 / month | 45 / month | FFmpeg + speech-to-text |
| "Raw clips to fully engaging content": motion graphics, captions, colour grading | Planned for v2 | 3 / month | 25 / month | FFmpeg + HyperFrames (+ style analysis) |

Hard rules already decided in the DB doc: 1 to 10 clips named `1`..`10`, combined
clip duration at most 180 s, an optional inspiration video that does not count
toward that total, the latest 5 finished videos kept per user, source files
deleted after processing.

## 2. Recommendation in one page

1. **Do auto-caption first, with FFmpeg + faster-whisper only.** Burn captions in
   with FFmpeg's `ass` filter. It is the cheapest, fastest and most predictable
   path, and it is the feature that is "Available now".
2. **Keep HyperFrames for v2.** It can render animated captions, but it needs
   headless Chrome, runs at roughly real time on one measurement, and brings far
   more moving parts. It earns its cost once we add motion graphics.
3. **Do not ship yt-dlp in v1.** Uploads cover the inspiration video. Fetching
   from YouTube/TikTok/Instagram links carries terms-of-service and copyright
   risk, an SSRF risk, and a standing maintenance cost. Revisit after legal review.
4. **Run the heavy work in a separate worker, never in a web request.** Vercel
   Functions cannot take large uploads or run FFmpeg for minutes. The browser
   uploads straight to Neon Object Storage with presigned URLs; a worker container
   pulls jobs from Postgres.
5. **Spend the first 1 to 2 days on spikes** (section 11) that settle the four
   biggest unknowns before we write the real code.

## 3. The four tools: what research found

Confidence labels: **[doc]** read in the project's own docs or README,
**[summary]** came from a page summary rather than verbatim text,
**[mine]** my estimate or inference, to be confirmed by a spike.

### 3.1 FFmpeg (core, used everywhere)

- License: LGPL 2.1 or later; the GPL applies to the whole build if GPL parts such
  as `libx264` are enabled **[doc, ffmpeg.org/legal]**. The legal page only covers
  *linking and distributing*. We would run `ffmpeg` as a server-side subprocess and
  not distribute it, which is the common reading, but **the page does not address
  hosted use and this is not legal advice**. The same page warns that for
  commercial products H.264/AAC patents "might be a problem" **[doc]**.
- Jobs we need it for: probe and validate, normalise clips to one resolution /
  frame rate / audio format, concatenate, extract 16 kHz mono audio for the
  transcriber, loudness normalisation (`loudnorm`, EBU R128), 9:16 reframing
  (`crop`/`scale`/`pad`), caption burn-in (`ass`/`subtitles`), thumbnails, final
  H.264/AAC encode.
- The `ass` filter takes a file or an inline script and supports complex text
  shaping if libass is built with HarfBuzz **[doc]**. All six languages are
  Latin script, so simple shaping is enough.
- **Bug-in-waiting in our current code:** `backend/app/videos.py` runs
  `ffprobe ... -count_frames`, which decodes every frame. That is fine for a
  small validation, but slow on 500 MiB files. Drop `-count_frames` in the worker.

### 3.2 Speech to text (OpenAI Whisper family)

| Option | License | Strength | Weakness |
| --- | --- | --- | --- |
| `openai/whisper` | MIT, code and weights **[doc]** | Reference quality, simplest | Slowest; timestamps can be "inaccurate by several seconds" at utterance level |
| `faster-whisper` | MIT **[doc]** | Same models on CTranslate2; `word_timestamps=True`; Silero VAD; int8 on CPU | Weights are third-party conversions; their licence is not stated on the page |
| `whisperX` | BSD-2-Clause **[doc]** | wav2vec2 forced alignment for precise word timing; defaults exist for en, fr, de, es, it (torchaudio) and nl (Hugging Face) **[doc, alignment.py]** | Pulls in PyTorch (large image); words with digits or symbols get no timing; diarization needs a CC-BY-4.0 model we do not need |
| `whisper.cpp` | MIT **[doc]** | Good on CPU, tiny memory | Word timing is marked experimental; input must be 16 kHz mono WAV |

Benchmarks the maintainers publish (13 minutes of audio, `small` model, i7-12700K,
8 threads) **[doc]**: openai/whisper fp32 6m58s, whisper.cpp fp32 2m05s,
faster-whisper fp32 2m37s, **faster-whisper int8 1m42s**, int8 batched 51s.
Scaled linearly to our 3-minute cap, `small` int8 is about 25 s **[mine]**.
Medium and large on CPU are **not benchmarked** in the sources, so we measure.

Accuracy for our six languages (word error rate, %; from the Whisper paper
appendix, **[summary]**, verify at arxiv.org/html/2212.04356v1):

| FLEURS | de | en | es | fr | it | nl |
| --- | --- | --- | --- | --- | --- | --- |
| small | 10.2 | 6.1 | 5.6 | 15.0 | 9.8 | 16.4 |
| medium | 6.5 | 4.4 | 3.6 | 8.7 | 5.2 | 9.9 |
| large-v2 | 4.5 | 4.2 | 3.0 | 8.3 | 4.0 | 6.7 |

French and Dutch are the weakest at `small`; `medium` roughly halves the error.
`large-v3` and `turbo` per-language numbers are **not published** in the sources
we could read (the README chart is an image), so choose the model by spike, not
by paper.

Known failure modes and the documented mitigations **[doc]**: hallucination on
silence or music (use VAD, `vad_filter=True`, tune `min_silence_duration_ms`),
repeated text loops (`condition_on_previous_text=False`), wrong language
detection (pass the language explicitly; the alignment model is also chosen by
language code, so a wrong guess breaks alignment too).

**Recommendation:** `faster-whisper`, CPU, int8, language chosen by the user
(auto-detect restricted to our six as a fallback), VAD on,
`condition_on_previous_text=False`, word timestamps on. Model size is decided by
the spike: likely `small` for Free and `medium` for Pro if CPU time allows.
Add whisperX alignment only if faster-whisper's own word timings visibly drift
in the spike; it costs a large PyTorch image.

### 3.3 HyperFrames (HeyGen), for v2 motion graphics

- Open source, **Apache 2.0**, commercial use allowed **[doc]**. Media, fonts and
  music you add keep their own licences. The bundled Parakeet speech model is
  CC-BY-4.0 and one open issue questions a Pixabay-licensed sound-effects fallback
  **[doc/summary]**.
- Model: a video is HTML + CSS + JavaScript, timed with `data-*` attributes and
  a paused GSAP timeline, rendered deterministically to MP4 through headless
  Chrome and FFmpeg. "No React required." **[doc]**
- Requirements: Node.js 22.19+ (the README says 22.19+, the CLI error text says
  "older than 22", so the strict minimum is unclear), FFmpeg, and Chrome (the CLI
  can install one) **[doc]**. Each render worker is a separate Chrome, roughly
  256 MB each **[doc]**.
- **Captions on an existing video: yes.** `hyperframes transcribe` imports
  whisper.cpp JSON, OpenAI Whisper API JSON, SRT and VTT into a word array
  `[{text, start, end}]` and patches caption HTML automatically **[doc]**. So our
  own faster-whisper word timings can feed it. Captions are timed to the clip as
  it is, so cut first and caption second **[doc]**.
- Catalogue: about 450 ready-made blocks (captions, transitions, data charts,
  motion effects), shader transitions, per-pixel effects, a documented colour-grading
  pipeline, audio ducking, background removal **[doc/summary]**. Colour-grading
  and caption-catalogue pages were **not read** in detail.
- Speed: the only measured figure is 300 frames of 1080p (10 s of video) in
  9.8 s on unnamed hardware, about 1x real time **[doc]**. 4K is about 4x slower
  per frame. For a 3-minute video that is a few minutes of CPU **[mine]**.
  GPU is not required; `--gpu` only speeds up encoding.
- Deployment: Docker (`--docker`, pins Chromium, fonts and FFmpeg for
  deterministic output), an AWS Lambda distributed mode, a Cloud Run mode, and a
  HeyGen-hosted cloud render that bills HeyGen credits and is not on the Free plan
  **[doc]**. We would run the Docker route inside our own worker.
- Limits: fonts must be declared with `@font-face` and shipped; Linux without
  fonts now fails the render instead of drawing blanks; emoji support, maximum
  duration, and an official Docker image were **not stated** **[doc]**.
  Open issues include MP4 export dropping some CSS effects on video clips
  (titles only, not verified) **[summary]**.
- Maturity: very active, releases near-daily in December 2026 (v0.10.41 on
  13 Dec) **[doc]**. That also means fast-moving APIs, so pin the version.

### 3.4 yt-dlp (link ingestion, deferred)

- Licence: the Python package is the Unlicense. The prebuilt PyInstaller
  executables include GPLv3+ code and are GPLv3+ as a combined work **[doc]**.
  If we ever use it, install the pip package, not the binary.
- Needs for full YouTube support: `yt-dlp-ejs` plus a JavaScript runtime
  (Deno enabled by default; Node, Bun, QuickJS possible) **[doc]**. The README
  itself says the latest stable release is "often stale and prone to external
  breakage" and recommends nightly **[doc]**. Release cadence over the last six
  months was irregular, 7 releases with gaps from 5 to 63 days **[summary,
  first page only]**. Running it means a standing job to rebuild and redeploy.
- Useful safety options that exist **[doc]**: `--max-filesize`, `--no-playlist`,
  `--restrict-filenames`, `--limit-rate`, `--download-sections`; `--enable-file-urls`
  is off by default. The README gives **no general sandboxing advice**.
- Legal: the README text we could read says nothing about site terms or
  copyright **[doc]**. Secondary sources agree the risk depends on the site and
  jurisdiction, that downloading copyrighted material can break YouTube's terms
  regardless of the tool's licence, and that the music industry body IFPI listed
  the tool in an EU piracy-watchlist submission **[secondary, not authoritative]**.
- **Recommendation: out of scope for v1.** Section 9 sets out what a later,
  gated version would need.

## 4. Architecture

```
Browser ──(1) create job──────────────► FastAPI /api/v1/jobs  ──► Neon Postgres
   │                                        │  presigned PUT/POST URLs
   ├──(2) upload clips directly ────────────┴──────────────────► Neon Object Storage
   ├──(3) start job ──────────────────────► FastAPI  (verify objects, queue job)
   │                                                        │
   │                                    Worker container ◄──┘  (claims jobs from Postgres)
   │                                      ffprobe, ffmpeg, faster-whisper, (v2: HyperFrames)
   └──(4) poll status / get download ───► FastAPI (presigned GET, ownership checked)
```

Why this shape:

- **Uploads bypass our API.** Serverless functions have small request-body limits,
  and a 500 MiB upload through them is a non-starter. Neon supports presigned PUT
  and browser form POST uploads, a default open CORS rule (restrict it to our
  domains), objects up to 5 GiB in one request and 10 GiB with multipart
  **[doc, neon.com/docs/storage]**.
- **The worker is a long-running container.** Vercel offers **Daemons**
  (public beta): Dockerfile-built, restarted on crash, 1 to 8 GiB memory, up to
  4 vCPU, no inbound traffic, pulls work from a queue **[doc]**. They fit a
  worker, with caveats in section 8.
- **The queue is Postgres.** We already run Neon. A `queued` job is claimed with
  `FOR UPDATE SKIP LOCKED`, which works inside a normal transaction on the pooled
  connection. No new service. (`LISTEN/NOTIFY` does not work through the pooler,
  so the worker polls.)
- **The worker is portable.** It needs only `DATABASE_URL` and the S3 credentials.
  If Daemons do not work out, the same image runs on Fly, Railway, Cloud Run or
  Modal unchanged.

## 5. Job lifecycle

States: `awaiting_upload → queued → processing → succeeded | failed | cancelled`.
Worker stages inside `processing`: `validating → normalising → transcribing →
captioning → encoding → finalising`.

1. **Create** (`POST /api/v1/jobs`, authenticated). Body: feature, language,
   declared clip names and sizes, inspiration yes/no. The API checks the plan
   quota (section 7), rejects more than 10 clips or names that are not `1..10`
   style, inserts `edit_jobs` (`awaiting_upload`) and returns one presigned PUT
   URL per file. Keys look like `staging/<user>/<job>/clip-3.mp4`, never client-chosen.
2. **Upload.** The browser PUTs each file straight to storage. Short expiry
   (about 15 minutes), content type and key fixed in the signature.
3. **Start** (`POST /api/v1/jobs/{id}/start`). The API `HEAD`s every object,
   confirms the sizes match, records `edit_job_inputs`, sets `queued`.
4. **Validate** (worker). `ffprobe` each file: has a video stream, sane
   dimensions, duration. **Sum clip durations and reject above 180 s.** The
   inspiration video is checked on its own limits but excluded from the sum.
   Declared sizes and durations from the browser are never trusted.
5. **Normalise and concatenate.** Re-encode each clip to a common resolution,
   frame rate, pixel format and audio layout, then concatenate in clip-number order.
6. **Transcribe.** Extract audio, run faster-whisper with the chosen language.
7. **Caption.** Group words into lines (about 2 lines, a character budget suited
   to a 9:16 frame), write an ASS file with word-highlight styling.
8. **Encode.** Burn in captions and, optionally, normalise loudness. Upload the
   result to `users/<user>/videos/<video-uuid>.mp4`.
9. **Finalise.** One transaction, exactly as the DB doc specifies: lock the
   user's `app_users` row, mark the job succeeded, insert the `videos` row, mark
   videos beyond the newest 5 as `deleting`. Then delete those objects, keeping
   the `deleting` row until storage confirms.
10. **Clean up.** Delete staging objects (clips and inspiration video).

Failure handling: stable `error_code` values only (no raw logs in the database).
A heartbeat every 30 s; a reaper re-queues `processing` jobs whose heartbeat is
stale, up to 3 attempts, then marks them `failed`. Every step is idempotent so a
retry after a crash is safe.

## 6. Schema changes needed (migration `0002`)

The current schema from `0001` does not fit the flow exactly:

```sql
-- statuses: add 'awaiting_upload' (job exists, files not yet uploaded)
ALTER TABLE edit_jobs DROP CONSTRAINT edit_jobs_status_check;
ALTER TABLE edit_jobs ADD CONSTRAINT edit_jobs_status_check CHECK (
  status IN ('awaiting_upload','queued','processing','succeeded','failed','cancelled'));

-- worker bookkeeping
ALTER TABLE edit_jobs
  ADD COLUMN stage text,
  ADD COLUMN attempt_count smallint NOT NULL DEFAULT 0,
  ADD COLUMN worker_id text,
  ADD COLUMN heartbeat_at timestamptz;
CREATE INDEX edit_jobs_queue_idx ON edit_jobs (created_at) WHERE status = 'queued';
CREATE INDEX edit_jobs_stale_idx ON edit_jobs (heartbeat_at) WHERE status = 'processing';

-- inputs are registered before they can be probed, so duration is unknown at insert time
ALTER TABLE edit_job_inputs ALTER COLUMN duration_ms DROP NOT NULL;
ALTER TABLE edit_job_inputs ADD COLUMN validated_at timestamptz;
```

Open schema choice: whether to also store the caption file (SRT/VTT) as a second
object for download. If yes, add `captions_object_key` to `videos`.

## 7. API surface

Public routes need entries in `vercel.json` (today only `/api/v1/waiting-list/*`
is exposed). All require a valid Neon Auth JWT and are scoped by `user_id`.

| Route | Purpose |
| --- | --- |
| `POST /api/v1/jobs` | Create a job, check quota, return presigned upload URLs |
| `POST /api/v1/jobs/{id}/start` | Verify uploads, queue the job |
| `GET /api/v1/jobs/{id}` | Status, stage, error code (polled every 2 to 3 s) |
| `POST /api/v1/jobs/{id}/cancel` | Cancel a queued or processing job |
| `GET /api/v1/videos` | The user's `ready` videos, newest first (max 5) |
| `GET /api/v1/videos/{id}/download` | Ownership check, then a short-lived presigned GET |

The unauthenticated `POST /api/v1/videos/validate` stays private and is replaced
by the worker's validation stage.

**Quota.** Count `succeeded` jobs per `(user, feature_code, period)` per the DB doc,
and reserve a slot for jobs in flight so two parallel submissions cannot exceed
the limit; do the check under the same per-user row lock used for finalisation.
Define the free-plan period as a UTC calendar month; paid plans use their
subscription period once billing exists. Failed and cancelled jobs do not consume
quota.

## 8. Worker, hosting and risks

Image contents: Python, FFmpeg (distro build with libx264 and libass), a font set
for Latin text, faster-whisper plus the chosen model baked in (so no download on
first job), and, in v2, Node 22 plus Chromium for HyperFrames.

**Vercel Daemons, what the docs say:**

- Good: same project and same environment variables, so it already has the Neon
  S3 credentials that the Vercel integration injected; restarts on failure;
  memory up to 8 GiB and 4 vCPU; logs in the project.
- **Production only during the beta.** Preview deployments do not start daemons,
  so previews cannot process jobs. We would test the worker locally with Docker
  against the Neon `dev` branch.
- **Hobby plan limit:** 1 to 2 GiB instances and monthly CPU/memory quotas.
  Pro is needed for 4 to 8 GiB. Which Vercel plan you are on is not known to me.
- Memory is billed for every hour an instance runs, including idle time, so keep
  one small instance.
- No GPU, no autoscaling, no persistent local disk. Use `/tmp` per job and delete it.
- Rollouts overlap old and new versions briefly, so a job claimed by the old
  worker must remain valid for the new one.

**Cost risk on Neon:** a worker that polls the database every few seconds keeps
the Neon compute awake and burns compute hours. Use adaptive polling (fast while
jobs exist, back off to 30 to 60 s when idle) and measure.

**Neon storage caveats from the docs:** lifecycle rules are stored but **not
enforced** and there are no bucket notifications, so we must run our own cleanup
and reconciliation (the DB doc already calls for this). `DeleteObject` is a soft
delete, so storage cost does not drop the moment we delete.
Object storage is single-region with no CDN.

## 9. How the inspiration video and yt-dlp fit

- **v1:** the inspiration video is optional, uploaded like any clip, validated,
  stored under its own key, and deleted after the job. Its role in v1 is **not yet
  defined**; see decision 2.
- **v2 idea (needs a design spike):** analyse it with FFmpeg scene-detection
  (cut rate), loudness, and a colour palette, and turn the result into a style
  specification that selects a HyperFrames template, caption style and grade.
  This is my proposal, not something the research confirmed works well.
- **If link ingestion is added later, all of these must hold:**
  1. Legal review first, covering each supported site's terms, copyright and the
     EU context (euro pricing and European languages imply EU users).
  2. User-initiated only, with a rights attestation, a site allowlist, and a use
     limited to analysis, never re-hosting or re-publishing the source.
  3. Runs in its own container with no database credentials and restricted
     egress. Block private and link-local IP ranges (SSRF), keep `--enable-file-urls`
     off, always pass `--no-playlist`, `--max-filesize`, a rate limit, a hard
     timeout, and never use cookies.
  4. Use the pip package, pin and routinely rebuild it, and expect breakage
     whenever a site changes. Some sites also block data-centre IP addresses; I
     expect this but the sources did not state it, so test before relying on it.

## 10. Phases

| Phase | Scope | Rough size |
| --- | --- | --- |
| **0. Spikes** | The five checks in section 11 | 1 to 2 days |
| **1. Foundation** | Migration `0002`; S3 client and presigned URLs; job API; worker skeleton with claim, heartbeat and reaper; ffprobe validation; retention and cleanup; tests | about 1 week |
| **2. Auto-caption MVP** | Normalise and concat; faster-whisper; ASS captions; burn-in; finalise and keep-5; download; quota; frontend upload page (named clips, language, progress, result) | about 1 to 1.5 weeks |
| **3. Hardening** | Observability, abuse limits, failure and retry tests, account-deletion workflow, cost monitoring, CORS locked to our domains | about 1 week |
| **4. v2 engaging content** | HyperFrames templates and motion graphics, colour grading, music and loudness, inspiration analysis | separate plan after Phase 2 ships |
| **5. Link ingestion (optional)** | Only after legal sign-off, section 9 | separate |

Estimates are mine and assume one developer; treat them as order-of-magnitude.

## 11. Phase 0 spikes (settle these before building)

1. **Transcription quality and speed.** Take about 10 real clips per language
   (including a quiet clip and a music clip), run faster-whisper `small`, `medium`,
   `turbo` on a 4 vCPU box. Record CPU time, RAM, WER by eye, and word-timing
   drift. Decide the model per plan, and whether whisperX is worth its size.
2. **Worker host.** Build the image and run it as a Vercel Daemon (and locally in
   Docker). Confirm FFmpeg and the model run within the memory limit, that
   environment variables are injected, and that image size is accepted.
3. **Upload limits.** Confirm whether Neon's browser POST uploads honour a
   `content-length-range` condition (the docs say POST uploads work but not
   whether size conditions are enforced). If not, enforce size by `HEAD` after
   upload and by deleting oversize objects, since a presigned PUT cannot cap size.
4. **Caption burn-in.** Prove the ASS pipeline end to end on a vertical clip with
   all six languages and long words, and time the encode.
5. **HyperFrames feasibility** (for v2 planning only). Render a captioned 3-minute
   clip in the Docker image and record time and memory.

## 12. Decisions I need from you

1. **Output format.** Vertical 9:16? Resolution (720p or 1080p)? Frame rate? This
   drives encode time and storage cost.
2. **Inspiration video in v1.** Should the first release only accept and discard
   it, or should it influence anything (for example caption style)?
3. **Worker host.** Are you on Vercel Hobby or Pro? Are you happy with a Daemon
   (beta, production only), or should I plan for another host?
4. **Captions.** One default style, or a few templates? Also offer an SRT download?
5. **Data location.** Your Neon project is in `aws-us-east-1`, and your pricing and
   languages suggest EU users. Do you want a move to Frankfurt before storing user
   videos? Neon Object Storage supports `aws-eu-central-1`; moving later is harder.
6. **yt-dlp.** Confirm it stays out of v1.
7. **Model tier.** Same Whisper model for Free and Pro, or better accuracy as a
   Pro benefit?

## 13. Test plan

Per the DB doc plus the pipeline: ownership on every route; clip naming and the
10-clip maximum; the 180 s combined cap (and that the inspiration video is
excluded); optional inspiration; the sixth successful output replacing the
oldest; concurrent finalisation; delete-retry from `deleting`; temp and staging
cleanup; crash mid-job and re-queue; quota not exceeded by parallel submissions;
presigned URL expiry; a malformed or malicious media file (ffprobe rejects it);
and worker tests that run real FFmpeg on a few-second generated clip.

## 14. Sources

Read directly or through the research agents on 2026-12-13.

- HyperFrames: [repository](https://github.com/heygen-com/hyperframes),
  [docs](https://hyperframes.heygen.com/introduction),
  [rendering](https://hyperframes.heygen.com/guides/rendering.md),
  [captions and recuts](https://hyperframes.heygen.com/guides/captions-and-recuts.md),
  [AWS Lambda](https://hyperframes.heygen.com/deploy/aws-lambda.md),
  [cloud render](https://hyperframes.heygen.com/deploy/cloud.md),
  [determinism](https://hyperframes.heygen.com/concepts/determinism.md),
  [LICENSE](https://raw.githubusercontent.com/heygen-com/hyperframes/main/LICENSE)
- Whisper: [openai/whisper](https://github.com/openai/whisper),
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper),
  [whisperX](https://github.com/m-bain/whisperX),
  [whisper.cpp](https://github.com/ggml-org/whisper.cpp),
  [paper](https://arxiv.org/abs/2212.04356)
- yt-dlp: [repository](https://github.com/yt-dlp/yt-dlp),
  [releases](https://github.com/yt-dlp/yt-dlp/releases);
  legal commentary (secondary): [It's FOSS on the IFPI submission](https://itsfoss.com/news/yt-dlp-ifpi-piracy-watchlist/)
- FFmpeg: [legal](https://ffmpeg.org/legal.html), [filters](https://ffmpeg.org/ffmpeg-filters.html)
- Neon: [Object Storage overview and limits](https://neon.com/docs/storage/overview),
  [objects and presigned URLs](https://neon.com/docs/storage/objects),
  [S3 compatibility](https://neon.com/docs/storage/s3-compatibility)
- Vercel: Daemons documentation (https://vercel.com/docs/daemons), as summarised
  by the Vercel Daemons skill; limits change during the beta, so check the
  [limits page](https://vercel.com/docs/daemons/limits) before sizing.

**What the research could not confirm:** FFmpeg `subtitles`, `scale`, `pad`,
`xfade` and `concat` filter details (page cut off), yt-dlp's Python embedding
section and any legal text in its README, per-language accuracy for `large-v3`
and `turbo`, HyperFrames emoji support and colour-grading specifics, and CPU
timings for `medium` and `large` Whisper models. Section 11 covers the ones that
affect the build.
