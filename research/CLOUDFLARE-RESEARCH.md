# Cloudflare for Sublimer: what helps, what does not

Written 2026-12-17. Research only: nothing was set up or changed.

## 1. Short answer

- **Do not put Cloudflare's proxy in front of the website.** Vercel advises against it, and it would save you almost nothing.
- **Do use two Cloudflare products when the video worker is built:** **R2** (video storage with free downloads) and
  **Workers AI** (cheap Whisper transcription). This is where the cost saving comes from.
- **Today, the urgent safety gaps are settings in Neon Auth**, not something Cloudflare would fix (section 7).

## 2. What Cloudflare is

A network that sits between visitors and your servers, plus a set of products around it. "Safety" means it filters
attacks (DDoS, bots, abusive requests) before they reach you. "Saves server cost" means two different things:

1. **Caching:** it answers repeat requests itself, so your server does less work.
2. **Free downloads from R2:** most clouds charge per GB downloaded ("egress"). R2 does not.

For Sublimer, only the second matters much. Vercel already is a CDN with DDoS protection, and your large video files
never pass through Vercel (the browser talks to storage directly).

## 3. How Sublimer works now

| Part | Where it runs |
| --- | --- |
| Website (Next.js) and API (FastAPI) | Vercel, **Hobby** plan |
| Database, sign-in, video storage | Neon, **Free** plan, `us-east-1` |
| Uploads and downloads | Browser to Neon storage with presigned URLs |
| Video worker | Not built (`worker/caption.py` and `review.py` run locally) |
| Domain `sublimer.app` | DNS on `dns-parking.com` nameservers (usually Hostinger), traffic goes straight to Vercel |

## 4. Why not the proxy ("orange cloud") in front of Vercel

[Vercel's page on this](https://vercel.com/docs/security/reverse-proxy) recommends connecting visitors directly to its
network: a second proxy adds a network hop and can hide the visitor's IP from Vercel Firewall. A
[Vercel guide](https://vercel.com/kb/guide/can-i-use-a-proxy-on-top-of-my-vercel-deployment) also says Vercel's Bot
Protection stops working behind a proxy. If you ever use Cloudflare for DNS, set the records to **DNS only** (grey cloud).

What you already have for free on Vercel instead
([WAF pricing](https://vercel.com/docs/vercel-firewall/vercel-waf/usage-and-pricing),
[rate limiting](https://vercel.com/docs/vercel-firewall/vercel-waf/rate-limiting)):

| Protection | Vercel Hobby | Cloudflare Free |
| --- | --- | --- |
| DDoS protection | Included | Included |
| Custom firewall rules | 3 | 5 |
| Rate limit rules | 1 (counts among the 3), window 10 s to 10 min | [1, window 10 s only, per IP](https://developers.cloudflare.com/waf/rate-limiting-rules/) |

Cloudflare Free is not meaningfully stronger here.

## 5. The features worth using

### 5.1 R2 storage (highest value)

**The problem it solves.** Neon Free includes [5 GB of downloads per month](https://neon.com/pricing), and when a Free
project uses it up, **the project's compute is suspended**: the database and sign-in stop, not only the videos.
At an assumed 50 MB per finished video, about **100 downloads or plays** reach that limit. The studio tiles also load
video to draw preview frames, which counts too.

| | R2 | Neon Free | Neon Launch (paid) |
| --- | --- | --- | --- |
| Free storage | 10 GB | 5 GB | none, pay per use |
| Extra storage per GB-month | $0.015, rising to $0.0185 | not available | $0.023 |
| Downloads | **Free** | 5 GB, then suspended | 500 GB, then $0.09/GB |

Source: [R2 pricing](https://developers.cloudflare.com/r2/pricing/). New R2 subscriptions from 1 January 2027 pay
$0.0185; accounts started before then keep $0.015 until 15 March 2027. Free tier also covers 1 million writes and
10 million reads a month.

Example (my assumptions: 500 videos kept, 50 MB each = 25 GB; 150 GB downloaded a month): R2 about **$0.28/month**
at the new rate. Neon Free cannot hold or serve it. On Neon Launch, storage is about $0.58 plus compute and database
charges.

**Effort: small.** `backend/app/storage.py` already uses the S3 API, so it is mostly environment variables:

- `S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com`, `S3_REGION=auto`, new bucket and keys.
- Set bucket CORS for `sublimer.app`, `www.sublimer.app` (and `localhost` on the dev bucket).
- [Presigned PUT, GET, HEAD and DELETE work](https://developers.cloudflare.com/r2/api/s3/presigned-urls/). Presigned
  POST does not, and presigned URLs cannot use a custom domain.
- **Test one thing:** I could not confirm that R2 enforces the signed file size. `_start_job` in `jobs.py` already
  checks size and type after upload and deletes a mismatch, so there is a backstop, but an oversize file would still
  land in the bucket first.

**Bonus:** [lifecycle rules are enforced](https://developers.cloudflare.com/r2/buckets/object-lifecycles/), so a rule on
`staging/` cleans abandoned uploads (usually within 24 hours of expiry). Neon stores such rules but does not enforce them.

**What you give up:** Neon copies files when you branch the database; R2 does not, so use separate `dev` and `prod`
buckets. Production has no bucket yet, so **now is the cheapest moment to switch**.

### 5.2 Workers AI: Whisper transcription

[`@cf/openai/whisper-large-v3-turbo`](https://developers.cloudflare.com/workers-ai/models/whisper-large-v3-turbo/)
costs **$0.000513 per audio minute** and returns word-level start and end times, which the review room needs.
500 videos of 3 minutes is about **$0.77 a month**. The daily free allowance (10,000 "neurons") is roughly 200 audio
minutes by my calculation.

- Your worker could call it over HTTPS from anywhere. It then only needs FFmpeg, so a much smaller and cheaper machine.
- To check first: the page states no file size limit and no language list. Test all six languages against
  faster-whisper on the same clips. Audio leaves your stack (the model is listed with zero data retention), so mention
  it in your privacy policy.

### 5.3 Containers: a possible home for the worker

[Containers](https://developers.cloudflare.com/containers/pricing/) need Workers Paid ($5/month), bill only while
awake, and go up to 4 vCPU and 12 GiB. My estimate for a 3-minute render on `standard-3` (2 vCPU, 8 GiB): the $5
includes about 60 such jobs, then about $0.01 each. This needs a spike: I have not timed a render there.
Compare with Vercel Daemons (your earlier plan), which run in production only during beta and are tight on Hobby.
Containers need a small Worker to start them, which is extra code.

### 5.4 Nice to have

| Feature | Use for Sublimer | When |
| --- | --- | --- |
| [Turnstile](https://developers.cloudflare.com/turnstile/plans/) (free CAPTCHA, 20 widgets, no proxy needed) | Public forms. Your waiting list is Google-only, so there is little to protect now | If you add a contact or email form |
| Email Routing (free) | `support@sublimer.app` forwarded to Gmail. Needs DNS moved to Cloudflare | Before launch, if you have no mailbox |
| DNS (free, DNS only) | Needed only for Email Routing or a custom domain on R2 | Optional |

Email Routing comes from my background knowledge and was not re-checked today. Moving DNS means copying every record
first; a missed mail record breaks email.

### 5.5 Skip

Proxy/CDN, Bot Fight Mode (needs the proxy), Cloudflare Stream (a video hosting product you do not need for downloads),
and moving the Next.js app to Cloudflare Workers (a migration with no payoff today).

## 6. When to do what

| Stage | Action | Cost |
| --- | --- | --- |
| Now | Fix section 7. Add one Vercel rate limit rule on the sign-in and API paths | $0 |
| With the worker | Create R2 `sublimer-dev` and `sublimer-prod` instead of the Neon production bucket; try Workers AI Whisper | about $0 at test scale |
| Worker hosting decision | Spike one render on Cloudflare Containers and compare | $5/month |
| Before charging money | Move off Vercel Hobby: pricing guides report it is for [non-commercial use only](https://vercel.com/legal/terms#fair-use) (I did not read the terms themselves) | $20/month |

## 7. Safety items found while checking (Cloudflare does not solve these)

Read from Neon Auth settings on **production** (`main`) today. Nothing was changed.

1. **Email and password sign-up is on, with no email verification.** Anyone can create accounts with any address.
   Your product is Google-only, so turn it off.
2. **`localhost` is allowed** as a sign-in origin on production. Turn it off on `main`; keep it on `dev`.
3. Google sign-in uses Neon's **shared** credentials. Add your own before launch.

## 8. Decisions for you

1. Use R2 instead of a Neon production bucket? (I recommend yes.)
2. Turn off items 1 and 2 in section 7 on production?
3. Try Workers AI Whisper against faster-whisper in the worker spike?

You would create the Cloudflare account and keys yourself; expect to add a payment method to enable R2.

---

# Redis and caching

Added 2026-12-18. Research only: nothing was installed or changed.

## R1. Short answer

- **You do not need Redis now.** Nothing in the app today is slow or repeated enough to justify another service.
- **The caching that matters is for video previews**, because repeat downloads use up Neon's 5 GB.
- **Design the worker so it does not poll the database around the clock** (R5).

## R2. The two ideas

- A **cache** keeps a copy of an answer close by, so it is not fetched or computed again. The hard part is knowing when
  the copy is out of date, and never showing one user's copy to another.
- **Redis** is a very fast store held in memory, shared by all your server instances. It is used for shared caches,
  rate limits, counters and queues. It does not replace Postgres.

## R3. What you already cache

| What | Where | Enough? |
| --- | --- | --- |
| Public pages and built files | Vercel CDN, automatic for static Next.js output | Yes |
| Sign-in public keys (JWKS) | `backend/app/auth.py` | Yes |
| Settings and storage client | `config.py`, `storage.py` | Yes |
| Admin storage measurement (5 minutes) | `backend/app/admin.py` | Yes, per server instance |
| Backend sign-in token in the browser | `frontend/lib/api.ts` | Yes |
| Private answers (`/me`, admin) | `Cache-Control: no-store` | Correct: never cache these in the CDN |

## R4. Where caching would actually help

| Priority | Change | Why |
| --- | --- | --- |
| 1 | The worker saves a small **poster image** for each video; tiles show that and load the video only on play | Tiles currently load each video to draw its first frame |
| 2 | **Reuse the signed link** while it is still valid, and set `Cache-Control: private, max-age=...` on stored files | A new signed link is a new address, so the browser downloads the file again (my reading of the code, not measured) |
| 3 | Long browser cache for caption fonts in `frontend/public/fonts` (rename a file if it changes) | The review room loads them on each visit |

None of these needs Redis. R2's free downloads (section 5.1) also reduce the cost of getting this wrong.

## R5. The worker and Neon's free compute

Neon Free includes [100 compute hours a month](https://neon.com/pricing) and suspends the project when they run out.
Your compute is set to 0.25 CU, so that is about 400 hours of being awake, while a month has about 720.
A worker that checks the database every 30 to 60 seconds, as the video pipeline plan suggests for idle time, would
likely stop it from ever sleeping: about 180 compute hours a month.

Better: **wake the worker when a job starts** (the API calls it, or sends a queue message) and keep only an
occasional sweep for missed jobs. This should be settled in the worker plan.

## R6. When Redis would earn its place

| Trigger | Use |
| --- | --- |
| You need a rate limit that holds across all server instances | Today `_hits` in `admin.py` counts per instance. Job limits are already enforced in Postgres, so they are safe. A Vercel firewall rule covers the sign-in and waiting-list paths |
| Many users polling job status makes Postgres a bottleneck | Cache the status. Today each waiting user asks every 3 to 6 seconds, which Postgres handles easily |
| A public, expensive answer is requested very often | Cache it. Try the CDN or [Vercel Runtime Cache](https://vercel.com/docs/caching/runtime-cache) first |
| You want live progress or a job queue | Possible, but Vercel Queues or a direct wake-up call are simpler first |

## R7. If you add it later

[Upstash Redis](https://upstash.com/docs/redis/overall/pricing) is the usual choice with Vercel. Free: 500,000 commands a
month and about 256 MB. Pay as you go: $0.20 per 100,000 commands.

Watch out: a worker asking Redis for work every 5 seconds uses about 518,000 commands a month, over the free allowance.

Rules to keep: put the user's id in every key for private data, set an expiry on every entry, never store tokens or
secrets, and keep Postgres as the source of truth for quotas and access.

## R8. Caching options compared

| Option | Good for | Cost |
| --- | --- | --- |
| Browser cache | Fonts, posters, videos | Free |
| Vercel CDN (`s-maxage`) | Public answers that are the same for everyone | Included |
| Vercel Runtime Cache | Data shared by functions in one region, up to 2 MB an item | Plan limits apply |
| In-process memory | Small values where per-instance is fine | Free |
| Upstash Redis | Shared, exact counters and caches | Free tier, then pay per command |
