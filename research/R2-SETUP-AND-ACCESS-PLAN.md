# R2 setup, access for Claude, and how files are deleted

Written 2026-12-18. Status: **plan for review.** Nothing has been created in Cloudflare yet.
Follows the decision in `CLOUDFLARE-RESEARCH.md` section 5.1: all video files live in R2, Neon keeps only the database and sign-in.

## 1. The storage rule (replaces the idea of holding clips in Neon)

- Uploaded clips go **straight from the browser to R2** under `staging/`. They never touch Neon storage, so they cannot use up Neon's 5 GB download cap.
- The worker reads the clip from R2 (R2 downloads are free), makes the clean video and the words, and writes the clean video under `base/`.
- **When a job succeeds, the worker deletes that job's `staging/` files.** When Export finishes, the finished video is written under `videos/`.
- A lifecycle rule deletes anything still in `staging/` after 1 day (failed or abandoned jobs). Cloudflare removes expired objects usually within 24 hours of the expiry time, so in practice "1 day" means 1 to 2 days.
- The existing app code already deletes by prefix (`delete_prefix` in `backend/app/storage.py`) and already removes the oldest video when a user goes past 5. That path must also delete the user's `base/` file, the export, and the caption rows.

## 2. Two ways to give Claude access (choose one)

| | A. Cloudflare MCP | B. `cf` CLI sign-in |
| --- | --- | --- |
| What it is | Cloudflare's official remote server at `https://mcp.cloudflare.com/mcp`. Covers the whole Cloudflare API, including R2 | Cloudflare's new command-line tool (`cf`). `wrangler` still works and has the same R2 commands |
| Sign-in | You approve a Cloudflare OAuth page and pick the permissions | `cf auth login` opens a browser page with a one-time code |
| Reaches Claude | After you add it to Claude Code and restart | Claude runs `cf` commands in this terminal |
| Good for | Creating buckets, CORS, lifecycle rules, and the API token | Same, and it is scriptable and easy to repeat |
| Risk | Whatever permissions you tick on the approval page | The login is full-account unless you choose otherwise |

My pick: **B first** for this task, because the setup is a handful of commands and you can read each one. Add A later if you want me to work with Cloudflare day to day.

Either way, **R2 storage keys are a separate thing.** The app needs an Access Key ID and Secret Access Key for the S3 calls. Those are made once in the dashboard (or by API) and you put them into Vercel and `worker/.env` yourself. Claude will not see the secret.

## 3. Your steps (about 10 minutes)

1. Create or open your Cloudflare account and **add R2** (R2 asks for a payment card even on the free allowance; you are not charged inside 10 GB).
2. Install the CLI once: `npm install --global cf`, then check with `cf --version`.
3. Sign in with `! cf auth login` in this prompt. Approve the page in your browser. Then `! cf auth whoami` so I can see which account is connected.
4. Optional, for option A: `claude mcp add --transport http cloudflare-api https://mcp.cloudflare.com/mcp`, restart Claude Code, approve the OAuth page, and tick only **R2** permissions.

## 4. What Claude does after sign-in (dev only)

1. Create the dev bucket, for example `sublimer-dev` (private, no public URL).
2. Set CORS from a file. Origins: `https://sublimer.app`, `https://www.sublimer.app`, the stable dev address `https://lakhi-git-dev-abhay-kumars-projects-152880b0.vercel.app`, and `http://localhost:3000`. Methods: `PUT`, `GET`, `HEAD`. Allowed headers: `Content-Type`. Expose `ETag`.
3. Set the lifecycle rule: prefix `staging/`, delete after 1 day. Applying a lifecycle file **replaces** all rules on the bucket, so I list the existing rules first and keep them.
4. Check the endpoint and one test upload with a presigned URL from the app. Also test whether R2 refuses an upload bigger than the signed size (still unconfirmed; the app's size check after upload is the backstop).
5. You create the **bucket-scoped** storage token (Object Read and Write on `sublimer-dev` only) in the dashboard under R2, Account Details, Manage API tokens. Put the Access Key ID and Secret into Vercel Preview with `vercel env add ... --sensitive` and into `worker/.env`. Do not paste them in chat.
6. Vercel Preview variables to set: `S3_ENDPOINT_URL=https://<account id>.r2.cloudflarestorage.com`, `S3_REGION=auto`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`. The code already reads these.

## 5. Deleting, in full

| What | When | Who deletes it |
| --- | --- | --- |
| Raw clips and inspiration files in `staging/` | When the prepare job succeeds | Worker, by prefix |
| Leftovers in `staging/` | 1 to 2 days after upload | R2 lifecycle rule |
| Cancelled or failed job files | Right away when cancelled; otherwise the 1-day rule | App on cancel, then lifecycle |
| Oldest video past the keep-5 limit | When a new video is created | App: delete `base/`, `videos/`, caption rows, then the video row |
| A user's data on request | Manual | Delete by prefix `.../<user id>/` after you approve the list |
| Dev test data | Manual | Only after I show you the exact list |

Production gets its own bucket (`sublimer-prod`), its own token and its own rules. I will not create it until you approve.

## 6. What does not change today

The database change for captions (`0004`) is independent of this: it stores the words, the style and the location of the clean video. I apply it to the `dev` branch first and leave `main` alone.

## 7. Open points for you

1. Which of A or B for access? (Recommended: B.)
2. Is a 1-day expiry on `staging/` right, or do you want a longer window to retry failed jobs?
3. Do you have a Cloudflare account with R2 enabled already?

## 8. Progress (2026-12-18)

Done through the Cloudflare MCP (account `8b27ea35...`, R2 enabled, no buckets existed before):

- Bucket **`sublimer-dev`** created, location hint `weur`, **private**, the `r2.dev` public URL is **disabled**.
- CORS rule `browser-upload-and-playback`: origins `sublimer.app`, `www.sublimer.app`, the stable dev preview address and
  `http://localhost:3000`; methods `PUT`, `GET`, `HEAD`; header `Content-Type`; exposes `ETag`; max age 3600.
- Lifecycle rule `expire-staging-after-1-day`: delete objects under `staging/` after 86400 s, and abort multipart uploads after the same time.
- Repo: `.env.example` and the `storage.py` docstring now describe R2. Presigned PUT URLs from boto3 1.44 carry no checksum
  parameters, so no code change is needed for R2.

Credentials, done later the same day at the user's request:

- Cloudflare API token `sublimer-dev-r2-object-readwrite` (id `2d056b74...`): **Object Read and Write on bucket `sublimer-dev` only**.
  Its S3 key id is the token id and the secret is the SHA-256 of the token value. The values were visible in the Claude session
  that created them; rotate by deleting the token in the Cloudflare dashboard and creating a new one.
- Vercel **Preview (branch `dev`)** now has `S3_ENDPOINT_URL`, `S3_REGION=auto`, `S3_BUCKET=sublimer-dev`, `S3_ACCESS_KEY_ID`,
  `S3_SECRET_ACCESS_KEY` (all sensitive), and the `dev` preview was redeployed. **`worker/.env` still needs the same values** (not created; it is gitignored).

Verified against the real bucket with the backend's own `storage.py` (test objects deleted, bucket empty afterwards):

| Check | Result |
| --- | --- |
| Presigned PUT with the signed size and type | 200 |
| HEAD returns the right size and content type | yes |
| Presigned GET returns the same bytes | yes |
| PUT of a different size than signed (4096 vs 2048) | **403, nothing stored** |
| PUT with a different Content-Type than signed | **403** |
| CORS preflight from `sublimer.app` | 204, origin allowed, `PUT, GET, HEAD` |
| CORS preflight from another origin | 403, no allow-origin |
| Public `r2.dev` address | 401 (off) |
| `delete_prefix` cleans a job's `staging/` files | yes |

So R2 enforces the signed size and type; the open question in section 4 step 4 is answered. The post-upload `HEAD` check in `_start_job` stays as a backstop.

Not done on purpose: no production bucket, no Production env change, nothing deleted. The `dev` database still has 2 videos and 2 job-input
rows that point at objects in the old Neon `sublimer-dev` bucket; they stay until the user decides.

## 9. Production bucket (2026-12-18)

Bucket **`sublimer-prod`** created at the user's request: private, `weur` hint, public `r2.dev` address off.
CORS allows only `https://sublimer.app` and `https://www.sublimer.app` (`PUT`, `GET`, `HEAD`, `Content-Type`, exposes `ETag`);
no localhost, no preview addresses. Lifecycle: `staging/` objects deleted after 1 day. It is empty.

**Credentials (same day, at the user's request):** Cloudflare token `sublimer-prod-r2-object-readwrite` (id `8d22baa9...`), Object Read and
Write on `sublimer-prod` only. Vercel **Production** now has `S3_ENDPOINT_URL`, `S3_REGION=auto`, `S3_BUCKET=sublimer-prod`,
`S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` (all sensitive). The secret was visible in the Claude session that created it; rotate by
deleting the token in Cloudflare and recreating it.

Verified against the real bucket (test objects deleted, bucket empty): upload, HEAD, presigned download, oversize upload 403,
CORS allowed for `www.sublimer.app`, blocked for `localhost`, and the prod token is **denied on the dev bucket**.

**Not done:** a production redeploy. The variables apply to the next production deployment (the merge of `dev` into `main` will do it).
