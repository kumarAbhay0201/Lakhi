# Planner: the free plan's auto-caption frontend

Status (2026-12-15): the studio is **built and working end to end on the `dev` preview up to "In the queue"**: sign-in routing,
approved-only access, the flow-canvas layout, upload to the `sublimer-dev` bucket and the Library tab. No video is produced yet
because the worker does not exist. Remaining work is listed in section 12; sections 1 to 11 are the original design, kept for reference.
Builds on [`VIDEO-PIPELINE-PLAN.md`](VIDEO-PIPELINE-PLAN.md) (job flow, limits) and
[`ADMIN-PANEL-PLAN.md`](ADMIN-PANEL-PLAN.md) (who is allowed in). Follows the site's global CSS and dark/coral style.

## 1. What the user gets

The Free plan offers **5 auto-caption videos a month**. A user uploads 1 to 10 clips, picks a caption language, and
gets back one captioned 9:16, 1080x1920 video. They can keep the latest 5 results and download them.

Auto-caption languages: English, German, French, Spanish, Italian, Dutch.

## 2. What exists and what does not

| Piece | State |
| --- | --- |
| Job API (`POST /jobs`, `/start`, `GET /jobs/{id}`, `/cancel`) | Built, on production |
| Video list and download (`GET /videos`, `/videos/{id}/download`) | Built |
| Access gate (`waitlist` / `active` / `suspended`) and admin approval | Built |
| **Object storage bucket + `S3_*` variables on Vercel** | **Not set.** Job creation answers 503 until it is. |
| **Bucket CORS** (browser PUT from our domains) | **Not set.** Needed for direct uploads. |
| **Worker (FFmpeg + faster-whisper)** | **Not built.** A started job stays `queued` forever. |
| **`GET /api/v1/me`** (plan, access, this month's quota) | **Missing.** The page needs it (section 6). |
| **`GET /api/v1/jobs`** (the user's recent jobs) | **Missing.** Needed to resume after a page reload. |
| Frontend studio page | **Missing** (this planner) |

So the frontend can be built and tested up to the "queued" state now. A finished video appears only after the worker exists.
Ship order is in section 10.

## 3. Who sees what (state machine for the page)

The studio lives at **`/studio`**. It decides what to show from `GET /me`:

| Visitor | Page shows | Call to action |
| --- | --- | --- |
| Signed out | A short explanation and the Google button | "Sign in with Google" |
| Signed in, `waitlist` | "You're on the waiting list. We'll approve you soon." Quota hidden. Upload disabled. | None. Link back to the site. |
| `suspended` | "This account is suspended." | Contact link |
| `active`, quota left | The upload studio | "Make captions" |
| `active`, quota used up | Studio visible, upload disabled: "You've used 5 of 5 this month. Resets on <date>." | Link to pricing (Pro) |
| Backend 503 (storage not configured) | "Uploads are temporarily unavailable." | Retry |

The server is always the real gate: the buttons are hidden by the page and the API returns 403 anyway.
The home page nav changes for approved users: the Google button becomes **"Open studio"**.

## 4. The flow, step by step

```
Choose clips → rules check (in the browser) → Create job → Upload each file → Start → Processing → Result
```

1. **Pick files.** Drag-and-drop or a file picker (`accept="video/*"`, multiple). A second, optional, skippable
   "Inspiration video" slot, labelled "Optional. We don't use it yet." (v1 accepts and discards it).
2. **Pick the language.** A required select with the six languages, pre-filled from the browser language when it matches.
3. **Check the rules before sending anything.** Same rules as the server, so people get instant, specific errors and no
   bandwidth or quota is wasted:
   - 1 to 10 clips; names must be the clip number: `1.mp4`, `2.mov` ... with no gaps. If a file has a different name,
     the page offers **"Rename for me"**: it orders the files as dropped and renames them `1..N` in the browser
     (the upload uses the new name, the user's file is untouched). This keeps the naming rule from being a trap.
   - Types: mp4, m4v, mov, webm, mkv, avi. Per clip 500 MB, total 1.5 GB, inspiration 200 MB.
   - **Combined clip length at most 180 s.** Read each file's duration in the browser with an off-screen `<video>`
     (`loadedmetadata`). If a file's duration cannot be read, the page still allows it and the worker enforces the cap.
   - Show a running total: "3 clips · 1m 42s of 3m · 380 MB".
4. **Create job** (`POST /jobs`). Disable the button while the request runs. Errors map to plain messages (section 7).
5. **Upload** each file with a `PUT` to its presigned URL, sending the `Content-Type` header the API returned.
   Use `XMLHttpRequest` for real **per-file progress**. Upload 2 files at a time. Show a progress bar per file and an
   overall bar. The URLs expire in 15 minutes, so the page must not sit idle; if they expire it shows "Time ran out,
   start again" and creates a new job.
6. **Start** (`POST /jobs/{id}/start`) once every PUT succeeded. 409 means a file is missing or wrong: re-upload that file only.
7. **Processing.** Poll `GET /jobs/{id}` every 3 s for the first 2 minutes, then every 6 s, and **stop when the tab is hidden**
   (resume when visible). Show the stage in words: Checking your clips → Preparing → Listening → Writing captions →
   Rendering → Almost done. A **Cancel** button is available until it finishes.
8. **Result.** Show the video with a **Download** button (`GET /videos/{id}/download`, a link valid for 5 minutes, fetched
   when the user clicks, never stored) and "Make another". Show "This video is kept until you make 5 newer ones."
9. **My videos.** A list of the latest 5 with date, length, size and Download.

**Leaving and coming back.** Keep the job id in `sessionStorage` while a job runs. On load, if there is an open job, resume
at its stage (needs `GET /jobs`, or at least the id from storage). Upload progress is lost if the tab closes: the page
warns with `beforeunload` while uploading.

## 5. Screens and components (global CSS, no new UI library)

```
frontend/app/studio/page.tsx           gate + layout
frontend/app/studio/Studio.tsx         the state machine (idle → picking → uploading → processing → done / failed)
frontend/app/studio/FilePicker.tsx     drop zone, rename helper, per-file rows with remove buttons
frontend/app/studio/RulesSummary.tsx   totals and rule checklist
frontend/app/studio/UploadProgress.tsx per-file and overall bars
frontend/app/studio/JobStatus.tsx      stage text, cancel
frontend/app/studio/MyVideos.tsx       latest 5 + download
frontend/app/studio/QuotaBadge.tsx     "3 of 5 used · resets 1 Jan"
frontend/lib/studio/api.ts             typed calls (token cached like lib/admin/api.ts)
frontend/lib/studio/rules.ts           the rule checks, one place, unit-tested
frontend/lib/studio/upload.ts          XHR upload with progress, abort, retry
```

Styling: new `studio-*` classes appended to `globals.css`, reusing the variables, `.waiting-card`-style cards and the
admin quota bar look. A single column on phones; clips in a list, not a grid.

Copy rules: short, specific, no jargon ("clip 3 is 120 MB too big" rather than "validation failed"). No error shows a
raw server message unless it came from our API's `detail` text.

## 6. Backend additions this needs (small)

1. **`GET /api/v1/me`**: `{ access_status, plan_code, quota: {auto_caption: {used, limit, remaining}}, period: {resets_at}, open_jobs, ready_videos }`.
   Reuses `plans.monthly_quota` and `count_quota_used`, so it matches what job creation enforces. Add the path to `vercel.json`.
2. **`GET /api/v1/jobs?limit=5`**: the user's recent jobs (status, stage, error code, created, finished, video id). No object keys.
3. **Bucket CORS** limited to `sublimer.app`, `www.sublimer.app` and the preview domain, allowing `PUT` with `Content-Type`.
4. Optional: let `POST /jobs` return `max_total_duration_seconds` and the size limits so the page does not hard-code them.

## 7. Errors and how they read

| API answer | The user sees |
| --- | --- |
| 403 "You are on the waiting list." | The waiting-list state (section 3) |
| 403 "Monthly limit reached…" | "You've used all 5 for this month. Resets on <date>." |
| 429 (open jobs / too many) | "You already have a video in progress." with a link to it |
| 422 with a file message | The message, attached to that file's row |
| 409 on start | "Some files didn't finish uploading: 2.mp4" and a re-upload button for those files |
| 410 | "That took too long. Start again." |
| 502 / 503 | "Uploads are temporarily unavailable. Try again in a minute." |
| PUT failed (network) | Retry that file up to 3 times with a short wait, then "Upload failed: retry" |
| Job `failed` + `error_code` | A plain sentence per code (table to be agreed with the worker: `no_audio`, `too_long`, `unreadable_media`, `worker_timeout`) and "Try again" (no quota is used) |

## 8. Quality bar

- **Accessibility:** keyboard-operable drop zone and buttons, progress bars with `role="progressbar"` and values,
  status text in an `aria-live="polite"` region, visible focus, colour is never the only signal.
- **Mobile first:** big tap targets, works on a phone (many users film on phones); no hover-only features.
- **Performance:** the studio route is its own chunk; no video bytes pass through our server or Next.js.
- **Privacy:** never log file names or tokens; clear in-memory file references when the job is done.
- **Abuse:** the page's rules are convenience only. The API re-checks everything (sizes, names, quotas, open jobs).
- **Analytics:** none for now. If added later, count steps (picked, uploaded, started, finished), never file names.

## 9. Testing plan

- **Unit:** `rules.ts` (naming, gaps, 10-clip max, size limits, 180 s total, rename helper) with the same cases as the backend tests.
- **Component:** state machine transitions, error mapping, resume from `sessionStorage`.
- **End to end (preview or local, mocked storage):** waitlist user sees the gate; active user completes the flow up to
  `queued`; a quota-exhausted user cannot start; cancel works; expired URL path.
- **Manual on production** after the merge, in this order: your own approved account → one tiny test clip → watch it in
  the admin panel (Jobs, quota bar) → approve a friend → repeat.

## 10. Build order

| Step | Scope | Needs |
| --- | --- | --- |
| 1 | Backend: `GET /me`, `GET /jobs`, route entries, tests | nothing |
| 2 | Bucket + `S3_*` on Vercel, CORS | **you** (credentials), a bucket on `dev` first |
| 3 | `/studio` gate states, quota badge, file picker and rules (no upload yet) | step 1 |
| 4 | Create job → upload with progress → start → polling, ending at "Queued" | step 2 |
| 5 | My videos and download | worker (or a test row in `dev`) |
| 6 | Worker (separate plan, Phase 2 of the pipeline plan) | worker host decision |
| 7 | Home page: "Open studio" for approved users; pricing copy matches real limits | step 3 |

Until step 6, the studio ends at **"We've got your clips. Captions are being prepared"**. Do not enable it for friends until
the worker can finish a job, or their monthly quota is spent on jobs that never complete (queued jobs count toward the limit).

## 11. Decisions I need from you

1. **Route and name:** `/studio`, or something else (`/app`, `/create`)?
2. **Rename helper:** auto-rename dropped files to `1..N` in the order shown (recommended), or force users to rename on their own?
3. **Inspiration slot:** show it now (accepted and ignored) or hide it until v2 uses it?
4. **Caption look:** one fixed style for v1 (recommended), or let people choose from 2 to 3? Offer an SRT download too?
5. **Waiting-list users:** show them the studio in a locked state (they can see what's coming), or only the waiting-list message?
6. **Enable for friends only after the worker works?** (Recommended; otherwise queued jobs eat their quota.)
7. **Quota reset for testing:** you will want to re-test the free limit. A logged "reset quota" admin action (Phase E of the
   admin plan), or separate test accounts?
8. **Language default:** from the browser, or always ask?

## 12. Remaining tasks (status on 2026-12-15)

Finished items are removed from this list. Ordered by what to do first.

### A. Next, on `dev`
| # | Task | Notes |
| --- | --- | --- |
| 1 | **Find the cause of "The studio is unavailable"** | The `dev` database has no jobs and the bucket is empty, so **no real upload has been tested yet**. It appeared once after sign-in and could not be reproduced. The page now retries once and shows `(error NNN: ...)`; if it shows again, note that line |
| 2 | **Look over the redesigned studio on the preview** (desktop and phone) and fix spacing, wires and card sizes | Never seen rendered by me. Also decide whether to keep the coral accent |
| 4 | **Revoke the old `dev` credential** (`sublimer-dev-app`) | New one (`sublimer-dev-app-2`) is in the Preview variables and tested (2026-12-15); the old secret was shown in chat, so revoke it after your OK |
| 5 | **Set `STORAGE_CAPACITY_BYTES`** to your plan's allowance | The default is 5 GiB; the admin gauge is wrong if the plan differs |
| 6a | **Run one real upload** from `/studio` on the preview and confirm a job row and `staging/` files appear | Not done; blocked by item 1 |
| 6 | **Test the waiting-list redirect** with a second, unapproved Google account | Not tried yet; expect the message, then the home page |
| 7 | **Confirm the CORS preview address** | Only the stable `dev` alias was allowed; add the exact URL if an upload ever fails on a CORS error |

### B. Before anyone but you uses it
| # | Task | Notes |
| --- | --- | --- |
| 8 | **The worker** (FFmpeg normalise and join, faster-whisper captions, burn-in, finalise, keep latest 5) | Separate plan (pipeline Phase 2); needs the worker host decision. Without it no video is ever produced |
| 9 | **Agree stage and error names with the worker** (`STAGE_TEXT`, `ERROR_TEXT` in `lib/studio/rules.ts`) | Unknown codes show a generic sentence |
| 10 | **Do not approve friends for the studio yet** | Queued jobs spend their 5 a month |
| 11 | **Schedule the reaper** (`python -m app.maintenance`) | Removes abandoned uploads; needed once real users exist |

### C. Going live on `sublimer.app` (ask before touching production)
| # | Task | Notes |
| --- | --- | --- |
| 12 | **Production bucket (Phase B of `STORAGE-BUCKET-SETUP-PLAN.md`)**: `sublimer-prod`, its own credential, CORS for `sublimer.app` and `www.sublimer.app` only, Production variables | Secrets are set by you or piped with `--sensitive` |
| 13 | **Merge `dev` to `main`** (you do this) and run the live checks on `sublimer.app`: signed-out `/admin` and `/studio` show 404/401, approved account lands on `/studio`, upload reaches "In the queue" | This was step 5 of the admin plan and was never run |

### D. Later
| # | Task | Notes |
| --- | --- | --- |
| 14 | **Database tests**: set `TEST_DATABASE_URL` to the `dev` branch and run `pytest` (45 are skipped) | The quota and approval rules are only checked by hand SQL so far |
| 15 | **Component and end-to-end tests** for the studio | Only the upload rules have tests (9) |
| 16 | **Quota reset action for testing** | Admin plan, Phase E; until then, re-test limits with a separate account |
| 17 | **Pricing page copy** still lists "3 v2 feature videos / month" | Reword when the studio goes public |
| 18 | **Waiting-list approval emails** | No mail service yet; you tell people to sign in |
| 19 | **`npm audit` warnings** after adding vitest | Not reviewed (dev-tool dependencies) |
| 20 | **Inspiration video slot, caption style choice and SRT download** | v2; hidden or fixed for now |
