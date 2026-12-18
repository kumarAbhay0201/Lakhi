# Storage bucket setup plan

> **Superseded 2026-12-18.** Video files now go to Cloudflare R2, not Neon buckets. Follow
> [`R2-SETUP-AND-ACCESS-PLAN.md`](R2-SETUP-AND-ACCESS-PLAN.md). Do not create the Neon production bucket.
> The CORS list, smoke checks (section 5) and risks below still apply to R2 unless that plan says otherwise.

Written 2026-12-15. Status: proposal for review. Nothing has been created yet.

## 1. What we found (read-only checks on Neon)

- Object storage is **enabled** on the `dev` branch (`br-crimson-lab-awdafuoa`). Its S3 endpoint is
  `https://br-crimson-lab-awdafuoa.storage.c-12.us-east-1.aws.neon.tech`, region `us-east-1`, path-style addressing.
- There are **no buckets** on `dev` yet. `main` has not been checked (we do not touch production without asking).
- The backend already reads these settings (`backend/app/config.py`): `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`,
  `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, and optionally `STORAGE_CAPACITY_BYTES` (default 5 GiB).
- Object keys the code writes: `staging/{user}/{job}/clip-N.ext` (uploads) and `users/{user}/videos/{video}.mp4` (results).

## 2. Decisions to settle

| # | Decision | Recommendation |
| --- | --- | --- |
| 1 | One bucket per branch, or one shared | **One bucket per branch**: `sublimer-dev` on `dev`, `sublimer-prod` on `main`. Test uploads never mix with real users' videos. |
| 2 | Access level | **private**. Everything goes through short-lived presigned URLs; nothing is publicly readable. |
| 3 | Credentials | One **read + write** credential per branch (scopes `storage:read`, `storage:write`), with its own label. Rotate if it leaks. |
| 4 | Who handles the secret | **You.** The secret is shown once; you store it and put it in Vercel yourself. I never write it to a file, commit or log. |

## 3. Steps

**Phase A: `dev` (safe, can start now)**
1. Create bucket `sublimer-dev`, private, on `dev`. (Neon create-bucket call; I do this on your "go".)
2. Create a credential on `dev` (read + write). The secret appears once; you save it.
3. Set `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` for the **Preview** environment on
   Vercel. Values are piped in with `--sensitive`, never typed into files. Optionally set `STORAGE_CAPACITY_BYTES`.
4. Set bucket CORS (section 4).
5. Run the smoke checks (section 5).

**Phase B: production, only after Phase A works and you agree**
6. Repeat 1 to 4 on `main` with bucket `sublimer-prod`, using **Production** env values.
7. Merge `dev` to `main` (you do this) and run the checks once on `sublimer.app`.

## 4. CORS (the part most likely to bite)

The browser sends `PUT` straight to storage, so the bucket must allow it:

- Allowed origins: `https://sublimer.app`, `https://www.sublimer.app`, the Vercel preview domain for `dev`, and `http://localhost:3000` for local work (dev bucket only).
- Allowed methods: `PUT` (uploads), `GET` and `HEAD` (downloads).
- Allowed headers: `Content-Type` (plus any `x-amz-*` header the presigned URL signs).
- Exposed headers: `ETag`. Max age: 3600 s.
- Production bucket: **only** the two real domains. No wildcard.

Open question: I do not yet know whether the Neon tools can set CORS, or whether it is a dashboard setting. If tools cannot, you
set it in the Neon console and I give you the exact rule to paste.

## 5. How we verify (in order)

1. **Backend sees the bucket:** admin storage gauge shows a measured size instead of "not configured".
2. **Presign works:** create a job from `/studio` and watch the upload start with no CORS error in the browser console.
3. **Size and type are enforced:** a PUT with a different size or `Content-Type` than signed must be rejected (pipeline plan spike 3). If Neon ignores the signature, the server-side `head_object` check after upload is our backstop and we note it.
4. **Download works:** manually put a small mp4 at a `users/.../videos/...` key, then use the Download button.
5. **Cleanup works:** cancel a job and confirm its `staging/` files are deleted; run `python -m app.maintenance` once and read the result.
6. **Wrong-user access:** try to download another user's video id; expect 404.

## 6. Risks and limits

- Capacity is a plan limit Neon's S3 API cannot report, so `STORAGE_CAPACITY_BYTES` must match your plan or the gauge lies.
- Orphaned files (abandoned uploads) are removed by the reaper; it must be scheduled (Vercel Schedules or a manual run) once real users exist.
- Rotate the credential if it is ever pasted in chat, a log or a commit.
- Until the worker exists, jobs stay `queued`: bucket setup lets uploads work, not videos finish.

## 7. What I need from you

- A "go" for Phase A (create `sublimer-dev` and a credential on the `dev` branch).
- You save the secret and give Vercel Preview the five `S3_*` values (I can run the `vercel env add ... --sensitive` commands if you paste the secret into the terminal prompt yourself, not into chat).
- Your plan's storage allowance, to set `STORAGE_CAPACITY_BYTES`.
