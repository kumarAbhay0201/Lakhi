# Where the caption worker will run in production

Written 2026-12-18. Status: **options for review, nothing chosen or bought.**
The worker is `worker/run.py`: it takes queued jobs from the database, does the video work, and writes the result to R2.
It already handles both job kinds (prepare captions, export). It needs somewhere to run all the time.

## 1. What the worker needs (measured on your PC, 2026-12-18)

- **Speed:** a 15 second clip took about 15 seconds to transcribe and 15 seconds to join and encode. A 30 second video took
  about 10 seconds to render with captions. So transcription runs at about real time and is the slowest step. A 3 minute
  video is roughly 3 minutes to transcribe plus 1 to 2 minutes of video work.
- **Memory:** the speech model is about 1 GB, plus FFmpeg on a 1080x1920 video. Plan for **4 GB**. 2 GB is risky.
- **CPU:** 2 vCPU is the practical minimum. No graphics card is needed.
- **Always on or started by a trigger.** Today it polls the database every 4 seconds, so it must stay running.
- **Secrets it holds:** the production `DATABASE_URL` and the R2 key for `sublimer-prod`. Use a separate R2 key that can
  only touch that bucket, and keep both out of the repository.
- **Output to the internet:** only to Neon and R2. It accepts no incoming traffic.

## 2. The real limit is the queue, not the price

One worker handles one job at a time. A rough estimate: about 5 minutes for a new video and 1 to 2 minutes per export, so
**about 10 new videos an hour per worker**. If 10 people press **Make captions** together, the last one waits about 50
minutes. That is the first thing real users will notice.

Two ways to shorten it, in order of effort:
- **Run 2 workers** on a 4 vCPU machine, or two small machines. The queue code already supports several workers.
- **Move transcription off the worker.** Cloudflare Workers AI Whisper costs about $0.0005 per audio minute and returns
  word timings. A video would take seconds instead of minutes, and the worker would only run FFmpeg. To check first:
  the six languages against the current model, file size limits, and a privacy policy line (audio leaves your system).

## 3. Options

| Option | Rough cost | Good | Not good |
| --- | --- | --- | --- |
| **A. Your PC** | $0 | Fine for testing | Off when you sleep; never for real users |
| **B. One small server (VPS) with Docker** | About 5 to 7 euros a month for 2 vCPU and 4 GB (Hetzner CX23 class) | Simplest and cheapest; no cold start; the same image can run twice | You patch and watch it; one machine is a single point of failure |
| **C. Vercel Daemon** | Docs: Hobby is 1 to 2 GiB and 10 vCPU-hours a month; Pro bills Active CPU and memory. One report says $0.128 per CPU hour and $0.0212 per GB-hour | Same dashboard and deploys as the site | Beta; production only (no dev test); memory is billed while idle; Hobby is too small |
| **D. Fly.io Machine** | About $25 a month for 2 shared vCPU and 4 GB running all day; less if it stops when idle | Easy deploys; can stop when idle | Stopping needs a wake-up call from the API, which is extra code; price rose in October 2026 |
| **E. Cloudflare Containers** | $5 a month plan plus use | Already your account; pays only while running | Needs a small Worker to start it, and I have not timed a render there |
| **G. Vercel Functions plus Vercel Queues** (added 2026-12-18) | Pay for CPU and memory only while a job runs | No Docker and no server; scales by itself; same dashboard | Time limit per job: Hobby 300 s, Pro 800 s (1800 s beta). Memory 2 GB Hobby, 4 GB Pro. Queues and 5 GB bundles are beta. Not measured yet |
| **F. Run on demand (Cloud Run jobs, Modal)** | Pay per job | Cheapest at low volume; scales | Each job needs a trigger from the API, and slow starts add to every video |

Prices come from the vendors' pages and third-party reviews on 2026-12-18. They disagree with each other (Hetzner raised
prices in June 2026, and one guide says the CX23 can't be ordered at the moment). Check the live price page before buying.

## 3b. Why not simply let Vercel scale it? (answer to a question on 2026-12-18)

Docker is only needed for options B, C and D. Option G needs none, and it is a fair alternative because Vercel starts
more copies by itself when many jobs arrive, which solves the queue problem in section 2. What stands in the way:
- **Time limit.** One job must finish inside one invocation. Transcribing a 3 minute video on a 4 GB function could take
  4 to 8 minutes, so it fits Pro (800 s) but probably not Hobby (300 s). Fix: split the job into short steps, or move
  transcription to Workers AI so every step takes under a minute.
- **Size.** The speech model, FFmpeg and libraries are large. That needs the "large functions" beta (up to 5 GB).
- **FFmpeg captions.** The bundled FFmpeg must include the subtitle filter on Linux. It works on your PC; not yet checked there.
- **Trigger.** The API would send a queue message on Make captions and Export instead of the worker polling the database.

None of these is a blocker, but each needs a test. A one day spike answers them: run one real job in a Vercel Python
function and time it.

## 4. Recommendation

**Updated: try G first with a one day spike (needs Vercel Pro); fall back to B if it does not fit.**
If G works, you get automatic scaling with nothing to maintain. If a job does not fit the time or memory limits, use
**B: one 4 GB server running the worker in Docker, set to restart by itself.**

Why B is still a good fallback:
- It is the only option that is cheap, always on and needs no new code beyond a Dockerfile.
- Run **two worker processes** on it if the queue gets long.
- Add **Workers AI transcription** (section 2) when waiting time matters. That is a change to the worker only.
- Revisit Daemons or Containers once they leave beta and you know your real volume.

Not recommended: Vercel Hobby Daemons (too small), and a worker on your own PC.

## 5. What I would build for option B

1. A `worker/Dockerfile` (Python, FFmpeg through the existing package, the speech model baked in so the first job is not slow).
2. A short run guide: create the server, add the two secrets as environment variables, start the container, check the log.
3. A "worker alive" line in the admin Health page: the newest worker heartbeat and how many jobs are waiting.
4. A test on `dev` first, using a dev worker and the `sublimer-dev` bucket, then the production setup.

## 6. Decisions for you

1. Are you on Vercel **Hobby or Pro**? It decides whether G can work (Hobby: 300 s and 2 GB).
2. Do you want the one day spike of G first, or go straight to **B (one 4 GB server)**?
3. How many people do you expect to press **Make captions** in the same hour at launch? That sets one worker or two.
4. Are you comfortable with the audio going to Cloudflare Workers AI for transcription later?
