# Launch tools: MCP servers and a trailer skill

Written 2026-12-17. Nothing was installed.

## 1. MCP connectivity

An MCP server lets Claude use a site's data as a tool.

| Site | Official MCP? | Best option | Can it post or launch? |
| --- | --- | --- | --- |
| **Uneed** | **Yes** | [`https://mcp.uneed.best/mcp`](https://www.uneed.best/mcp) | No, read-only |
| **Product Hunt** | None found | Community: [jaipandya/producthunt-mcp-server](https://github.com/jaipandya/producthunt-mcp-server) | No, read-only |
| **Hacker News** | None found | Community: [devrelopers/hackernews-mcp](https://github.com/devrelopers/hackernews-mcp) | No, read-only |
| **Reddit** | None found | Community only, hard to set up in 2026 | Not advised |
| **Indie Hackers** | None found | Third-party [Apify scrapers](https://apify.com/solidcode/indiehackers-scraper/api/mcp) | No |

**So Claude can research these sites, but none of the options above will submit your launch.** Post by hand.

### Uneed
No account needed for 100 calls a day. Tools include product search, alternatives, reviews, trending, recent launches
and launch statistics. Submitting a product is on the website only.

```bash
claude mcp add --transport http uneed https://mcp.uneed.best/mcp
```

### Product Hunt
MIT licensed, 57 stars, last pushed April 2025, needs your own developer token. Note that the
[API docs](https://api.producthunt.com/v2/docs) say it **must not be used for commercial purposes** without asking
`hello@producthunt.com`. Using it to research your own product's launch is worth asking them about.

### Hacker News
No key needed; uses the official read-only API and Algolia search. A small project (17 stars), recently updated.
[HN's guidelines](https://news.ycombinator.com/newsguidelines.html) say **not to post AI-generated or AI-edited text**,
not to automate posting, and not to ask for upvotes. Write your Show HN post and replies yourself.

### Reddit
Third-party reports say API access now [needs Reddit's approval](https://contextbolt.com/blog/reddit-mcp/) and new public
access requests closed in late 2026. Reddit's policy page refused my fetch, so treat this as unconfirmed.

### Indie Hackers
The site refused my fetch, and search showed no official API or MCP. The scrapers are paid per use and may break or go
against the site's terms.

## 2. Trailer skill: `/brag`

[latent-spaces/brag](https://github.com/latent-spaces/brag): about 24,000 stars, MIT, updated 2026-12-16. It reads your
project and produces a short launch video with music, motion and share text. This is very likely the one you heard of.

```text
/plugin marketplace add latent-spaces/brag
/plugin install brag@brag
```

Then run in this repo:

```text
/brag
```

- On recent Claude models it switches to `/brag-slim` (the model designs and composes the video itself).
  `/brag --full` uses HyperFrames; `/brag --voice` adds narration.
- The full workflow needs Node 22+, FFmpeg on `PATH` and `npx hyperframes`. Check with `npx hyperframes doctor`.
- Output goes to `brag-output/`. Add that folder to `.gitignore`.
- It is third-party code that runs on your machine: skim its `SKILL.md` before the first run.
- Check what the video claims. Sublimer cannot yet produce a finished video for users, so show it as coming soon or
  wait for the worker.

### Alternatives

| Repo | Stars | Note |
| --- | --- | --- |
| [echris6/motion-video-kit](https://github.com/echris6/motion-video-kit) | ~1,500 | Heavier, with a critique loop |
| [charlie947/motion-graphics-skills](https://github.com/charlie947/motion-graphics-skills) | ~1,060 | 13 motion graphics skills |
| [AbubakrChan/product-launch-motion](https://github.com/AbubakrChan/product-launch-motion) | ~630 | Polished UI-style animation |
| [EveryInc/product-launch-video](https://github.com/EveryInc/product-launch-video) | ~100 | Uses Remotion ([free for up to 3 people](https://www.remotion.dev/docs/license/pricing)) |

I compared these by stars and descriptions only; I have not run any of them.
