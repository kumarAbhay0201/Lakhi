# SEO research: ranking Sublimer (sublimer.app)

Written 2026-12-20. Nothing in the codebase was changed.

**How reliable is this?** Competitor facts (titles, headings, sitemap folders, robots.txt, pricing) come from pages fetched
on 2026-12-20. The fetch tool returned converted text, so **meta descriptions and JSON-LD were often not visible**; those are
marked "unverified". Market-size, keyword-volume and "what works" claims come from vendor blogs and are directional only.
**No keyword-volume data was found** (it needs Ahrefs, Semrush or Google Keyword Planner), so every keyword priority below
is a hypothesis to check, not a measurement. Prices change often; re-check before you publish any comparison.

---

## 1. Summary and recommendation

1. **Sublimer is currently invisible to search engines.** No `robots.txt`, no `sitemap.xml` (both 404), one generic title for
   the whole site, no per-page metadata, no canonical, no Open Graph, and `/docs` and `/blogs` are empty stubs.
2. **The technical fixes are about a day of work** and are the first step (section 4).
3. **Do not try to rank for "AI video editor" or "AI captions".** Submagic, OpusClip, Captions, VEED, Kapwing and CapCut
   own those and have years of links. A new domain will not beat them for a long time.
4. **Win narrow, specific searches first**: a language-specific caption generator (German, French, Spanish, Italian, Dutch),
   "alternative to X" and "X vs Y" pages, and EU-specific angles (GDPR, European Accessibility Act, euro pricing).
5. **Realistic timeline:** indexing in days to weeks; first long-tail rankings in about 2 to 4 months; meaningful traffic
   in 6 to 12 months. (One vendor guide claims movement at 30 days and compounding by 90; treat that as optimistic.)
6. **Be honest about Sublimer's product.** Today it has one live feature (auto-caption, 6 languages). Content should
   promise only that. Do not write pages for features marked "coming soon".

---

## 2. What the repo looks like to a search engine

Stack: Next.js 15 (App Router) on Vercel, FastAPI backend, Neon, R2 storage. Domains: `sublimer.app`, `www.sublimer.app`,
`lakhi-one.vercel.app` (all serve content).

| Item | Current state | Problem |
| --- | --- | --- |
| `frontend/app/layout.tsx` | One `title` ("Sublimer — Make every clip count") and one `description` for every page | Every page shares the same title; no `metadataBase`, no title template, no Open Graph or Twitter card |
| `frontend/app/page.tsx` | `"use client"` for the whole home page | Content is still server-rendered (fetch confirmed), but the whole page ships as client JS. Split static sections into server components |
| Navigation | Home nav uses `<button onClick=scrollIntoView>` for Features and Pricing | Crawlers do not follow buttons. Use `<a href="/#features">` |
| `frontend/app/pricing/` | Empty folder | No indexable pricing page; pricing exists only as a section on the home page |
| `/docs`, `/blogs` | Headline plus one sentence | Thin pages. Either fill them or mark `noindex` until they have content |
| Images | Brand logo is `<img alt="">`; the product preview is built from CSS divs | No real screenshot, no alt text, no `next/image`. Nothing for image search or social cards |
| `robots.txt`, `sitemap.xml` | **Both 404** | Search engines get no guidance |
| Apex vs `www` | Both return 200 with identical content, no redirect | Duplicate content risk. Pick one canonical host (below) |
| `/studio`, `/admin` | `robots: noindex` set in their layouts | Good. Also add them to `robots.txt` |
| Auth callback, `/api/*` | No explicit rule | Should be disallowed in `robots.txt` |
| Structured data | None | No Organization, SoftwareApplication or FAQ markup |
| Hero copy | "AI-powered video workflow", "Clips to upload-ready content" | No searchable phrase such as "caption", "subtitle", "auto captions". Only the feature card says "Auto-caption" |
| Demo asset | `/public/demo/base.mp4` and `captions.json` exist | A real captioned demo is the best conversion and SEO asset; it is not on the home page |

Google indexing status of `sublimer.app` could **not** be checked (Google blocked the automated fetch). Check it yourself in
Search Console.

---

## 3. The market

### 3.1 What buyers search for
Pattern seen across competitor titles and headings (not volume data):

- Tool queries: "auto caption generator", "AI caption generator", "auto subtitle generator", "add subtitles to video",
  "video subtitle generator", "subtitle generator", "SRT generator".
- Platform queries: captions for TikTok, Instagram Reels, YouTube Shorts, LinkedIn.
- Style queries: "animated captions", "karaoke captions", "word-by-word captions", "best font for subtitles" (Sublimer
  already ships nine caption styles and fonts, which supports this angle).
- Comparison queries: "Submagic alternative", "OpusClip alternative", "Captions vs CapCut", "best auto caption generator".
- Language queries: "add subtitles to video" per language; German searchers use "Untertitel automatisch erstellen".

### 3.2 Market size
Published figures disagree wildly because they define the market differently, so none is reliable:
about $0.38 billion (captioning and subtitling, 2026), about $0.54 billion (video captions service), about $2.85 billion
(AI subtitle generation), about $7.2 billion (captioning and subtitling solutions). Use none in marketing without citing the
source. The more useful fact is that all the leading tools market to short-form creators and teams.

### 3.3 Tailwinds worth using
- **European Accessibility Act**: enforceable since 2025-06-28 for digital products and services sold to EU consumers;
  vendor sources say video published after that date should carry captions. Kapwing already has an EAA checklist post and
  an EAA section on its caption page, so the angle is proven but not yet crowded for non-English. Sources disagree on
  scope and on exemptions for micro-enterprises, so **link to the Directive text and do not give legal advice**.
- **CapCut caption pricing confusion**: Descript's article (updated 2026-07-29) says CapCut auto-captions now need a Pro
  subscription. CapCut's own tool page and OpusClip's roundup still describe CapCut captions as free. The sources
  conflict. If CapCut's own pricing page confirms a paywall, a dated and sourced "CapCut captions: what's free now" page
  is a strong opportunity. **Verify on CapCut's pricing page before writing it.**
- **Sound-off viewing** is cited everywhere ("85%"), but no primary source was found. Do not repeat the number without one.
- **Europe and GDPR**: no competitor page found leads with EU data handling. Sublimer's euro pricing and six European
  languages fit this. You must be able to state truthfully where files are processed and stored before using the claim.

---

## 4. Competitors

### 4.1 Overview

| | Submagic | Captions (captions.ai) | OpusClip | VEED | Kapwing | CapCut |
| --- | --- | --- | --- | --- | --- | --- |
| Core pitch | Captions and edits for viral shorts | "Personal agent for creative work" | Long video into viral clips | Browser editor, 125+ language subtitles | Browser editor, 100+ language captions | Free editor with auto-captions |
| Free plan | Unclear: pricing page shows none, FAQ mentions 3 videos with watermark | About 200 credits once, export needs subscription | 60 credits/month, watermark | Free to start | Free with watermark, 4-min exports | Free editor; caption status disputed |
| Paid entry | $19/month ($12 annual) in some sources; INR shown on the fetched page | $29.99/month (Max) | $15/month (Starter) | $12 to $20/month (sources differ) | not verified | about $19.99/month Pro |
| Social proof | "4M+ creators", Trustpilot 4.8, G2 4.9 | "20M+ creators", press logos | "20M+ creators" | 4.6 from 2,100+ reviews | about 12 named testimonials | n/a |
| Languages | 118 claimed, 19 site locales | not stated | "English, German, Spanish, French and more" | 125+ | 100+ | 50+ |

Smaller caption-first tools: Zubtitle (free: 2 videos/month, watermark, 720p; Guru $19/month), Klap (no free plan;
about $14 to $94/month), Vizard (60 free credits/month), Quso, Descript (free plan, 1 hour/month).

### 4.2 What each one does for SEO

**Submagic** (closest competitor in positioning)
- Title: "Submagic - AI captions and edits for viral shorts". H1: "Turn your raw videos into viral shorts".
- Sitemap is an **index of 19 per-locale sitemaps** (en, fr, de, es, pl, it, pt, pt-br, nl, hi, el, ro, ar, ja, da, sk, cs,
  hu, bg). Child sitemaps were not read, so URL counts are unknown.
- Visible programmatic families: `/auto-subtitle-generator/<language>-subtitles` (**44 language pages**),
  `/tools/<platform>-<type>` (about 16), `/alternatives/<competitor>` (8: captions, opus-clip, zubtitle, quso-ai, veed,
  capcut, descript, kapwing), `/features/*` (18), `/solutions/*`, plus `/vs/<a>-vs-<b>` translated into many locales.
- Alternatives pages open with the claim ("Submagic is the Opus Clip alternative that also edits your short videos"),
  then a comparison table, per-tool "best for", and dated notes.
- `robots.txt` explicitly **allows** OAI-SearchBot, GPTBot, ChatGPT-User, ClaudeBot, PerplexityBot, Google-Extended and others.
- Heavy trust signals: "4M+ creators", review scores, big-brand logo wall, a Success Stories section.

**Captions (captions.ai)**
- Repositioned as an AI agent, so it barely targets the word "captions" on the homepage.
- Single sitemap of about 194 URLs: 69 blog posts, 42 `/styles/*`, 23 `/solutions/*`, 21 `/tools/*`, 14 `/features/*`,
  13 `/use-cases/*`, 2 `/vs/*` (capcut, descript). No language folder, no alternatives folder.
- Weak spot: web app in English only (per Submagic's comparison page, which is a rival's claim).

**VEED** (best model for a tool-page template)
- Title: "Auto Subtitle Generator - Free to Start, 99.9% Accurate - VEED". Description: "Generate subtitles for video and audio in
  minutes, or tell VEED AI the style you want. 125+ languages, dynamic subtitles for Reels & TikTok. Free to start."
- Page layout: exact-match H1, 3-step how-to, embedded 3-minute YouTube demo, 4 feature blocks, 10-question FAQ,
  testimonials, "related tools" link lists.
- JSON-LD seen: `SoftwareApplication` (rating 4.6, 2,139 ratings), `BreadcrumbList`, `HowTo`, `VideoObject`, `FAQPage`.
- **Parent and child pages**: `/tools/auto-subtitle-generator-online/{language}-subtitles` (about 40 languages) plus use
  case pages, and localized copies of whole tool families (`/de-DE/werkzeuge/...`).
- Single big sitemap (3.9 MB), `robots.txt` blocks only login, signup and API paths.

**Kapwing**
- Title: "AI Caption Generator — Add Captions To Videos Automatically". About 1,800 to 2,200 words, 9-question FAQ, 3-step
  how-to, 12 named testimonials, an EAA section, 21 locale versions of the same page.
- Strong hub-and-spoke linking: caption generator links to translator, sync, closed captions, SRT and VTT makers, font
  guide, "captions vs subtitles" guide, and platform tag pages.
- Sitemap index with 12 child sitemaps (help, blog, resources and others), updated through 2026-12-18.

**OpusClip**
- Homepage title: "OpusClip: #1 AI video clipping tool to create viral shorts". Targets clipping, not captions.
- Publishes listicles that rank itself first, e.g. "9 Best Auto Caption Generators for Videos" (about 5,000 words, no
  tables, one-line "at a glance" list, FAQ section). Its own methodology says it did not hands-on test competitors.
- Its pages contradict each other (free plan "60 credits" vs "60 minutes"; accuracy "99%" vs "97%"). A competitor that
  publishes **dated, consistent, sourced** numbers has an opening.

**CapCut**
- "Add Subtitles to Video Free | Restyle Your Video - CapCut". H1 "Add Subtitles to Video Online". Features, benefits,
  use cases, how-to, FAQ. Relies on brand strength and a free-to-start message.

### 4.3 Patterns every competitor shares
1. An exact-match tool page: title, H1 and URL all say "caption generator" or "subtitle generator".
2. How-to steps, an FAQ of 8 to 10 real questions, and an embedded demo.
3. Hub-and-spoke: one big page linking to language, platform and format pages.
4. Dedicated "alternative" and "vs" pages (Submagic: 8 alternatives; Captions: 2 `/vs` pages).
5. Review scores and creator-count claims near the top.
6. Free-to-start wording in the title.

### 4.4 Gaps Sublimer can use
- **No competitor page found targets European creators with native-language pages** beyond Submagic's 44 language pages.
  Sublimer supports German, French, Spanish, Italian and Dutch captions: write those pages in the native language by hand.
- **Pricing transparency**: competitors disagree with themselves on free limits. Publish exact limits (Free: 5 caption videos/month).
- **Caption styling depth**: nine new caption styles shipped. `/styles/<name>` pages work for Captions (42 pages), so
  style pages with real previews are a proven pattern.
- **Euro pricing and EU focus**: Submagic's fetched page showed rupee prices; Captions shows USD.
- **Weak competitor points to be careful with**: do not repeat rival claims (such as Captions being English-only) unless you re-check them.

---

## 5. Strategy

### 5.1 Positioning and keywords
Pick one sentence and repeat it everywhere: *"Sublimer adds accurate, animated captions to your videos in English, German,
French, Spanish, Italian and Dutch."* Everything else (editing, motion graphics) is "coming soon" and must not be a target.

Starting keyword list (**all unverified; check volume and difficulty first**):

| Tier | Target | Page |
| --- | --- | --- |
| Brand | "Sublimer", "Sublimer app" | Home (will rank once indexed) |
| Core | "auto caption generator", "AI caption generator", "add captions to video" | `/tools/auto-caption-generator` or home. Hard; expect to wait |
| Language | "German subtitle generator", "Untertitel automatisch erstellen", "sous-titres automatiques vidéo", "subtítulos automáticos para vídeo", "sottotitoli automatici video", "automatisch ondertitels maken" | `/<locale>/...` pages (5 languages) |
| Style | "animated captions", "karaoke captions", "TikTok caption styles", "subtitle fonts" | `/styles/*` and blog |
| Compare | "Submagic alternative", "Captions app alternative", "OpusClip alternative", "Submagic vs Captions" | `/alternatives/*`, `/vs/*` |
| Compliance | "EAA video captions", "WCAG captions for video" | Blog |

### 5.2 Site structure to build
```
/                          home (caption-focused H1, demo video, FAQ, pricing summary)
/pricing                   real pricing page (folder already exists, empty)
/tools/auto-caption-generator       main tool landing page (VEED-style template)
/captions/{language}       en, de, fr, es, it, nl  (5 to 6 pages, hand-written, not translated by template)
/styles                    index of the nine caption styles
/styles/{style}            one page per style with live preview
/alternatives/{competitor} start with submagic, opus-clip, captions-app, capcut, veed
/vs/{a}-vs-{b}             only comparisons you can support with sourced facts
/blog/{slug}               5 to 10 posts first
/docs/{slug}               how-to articles that double as support pages
/about, /contact, /privacy, /terms   trust pages
```
Keep the signed-in app (`/studio`, `/admin`) out of the index.

### 5.3 Content that fits Sublimer
First ten pieces, in order of effort versus payoff:
1. Home page rewrite with caption keywords in H1, hero text, alt text and FAQ.
2. `/pricing` page with exact limits and a euro price.
3. Main tool landing page (VEED template, section 4.2).
4. Five language pages, written natively.
5. "Submagic alternative" and "OpusClip alternative" pages.
6. "Best font for subtitles" (uses the fonts already bundled: Anton, Bebas Neue, Montserrat, Poppins and others) with live previews.
7. "Captions vs subtitles" and "how to make SRT" explainers (both topics are linked from Kapwing and VEED).
8. EAA video captions explainer (cite the Directive).
9. Dated "what free caption tools really include" comparison (the gap in 4.2).
10. Product update posts when features ship.

**Guardrails from Google's policy**: the scaled content abuse policy applies to mass-produced pages whether written by AI or
people. Third-party posts describe 2026 spam updates (March, June, August, September, and one claimed for December; these
sources disagree on dates, so check Google's Search Status Dashboard). Bulk keyword-swap pages are the usual trigger.
Rule: **no page without something unique** (real preview, real limits, real screenshots, native-language writing, a
verified number). Start with about 20 good pages, not 200 thin ones.

### 5.4 AI search (ChatGPT, Perplexity, Google AI Overviews)
- **Allow AI crawlers** in `robots.txt` (Submagic does this explicitly). Not allowing them removes you from AI answers.
- **`llms.txt` is low priority.** Several 2026 studies (SE Ranking on about 300,000 domains; Ahrefs on about 137,000) found
  no citation benefit, and Google says it does not use the file. It is cheap to add, but do it last.
- What reportedly does matter: direct answers in the first lines, definition blocks, comparison tables, FAQs, cited
  sources, and mentions on other sites. Write pages so that a one-paragraph answer can be lifted from them.

### 5.5 Backlinks and trust
New domains have almost none, so this will be the slowest part.
- Launch listings: Product Hunt, Uneed (has a free read-only MCP), AlternativeTo, SaaSHub, Peerlist, Fazier, DevHunt.
  Link attributes conflict across sources (Product Hunt, G2, Capterra often nofollow; small boards more often dofollow), so
  **expect traffic and trust, not link equity**, and inspect each outbound link yourself. See
  `LAUNCH-TOOLS-RESEARCH.md` for HN, Reddit and Indie Hackers rules (Hacker News forbids AI-written posts).
- Review sites: ask the first free users for honest G2 / Trustpilot / Google reviews. Competitors show review scores
  prominently; you have none yet.
- Creator outreach: send the free plan to a few European creators in each language for honest mentions.
- Publish original data (for example caption accuracy test results per language) that others can cite.
- Avoid paid link packages and mass directory submissions; they are what spam updates target.

---

## 6. Technical implementation plan (Next.js 15 App Router)

Do these in order. Estimated effort: about one day.

1. **Pick one host.** Choose `https://sublimer.app` (no www) or `https://www.sublimer.app`, then 301-redirect the other
   (Vercel domain settings) and block indexing of `lakhi-one.vercel.app` (redirect it, or send `X-Robots-Tag: noindex`).
2. **Root metadata** in `frontend/app/layout.tsx`: `metadataBase: new URL("https://sublimer.app")`,
   `title: { default, template: "%s | Sublimer" }`, a keyword-bearing description, `openGraph` (type, siteName, image),
   `twitter` card, `alternates: { canonical: "/" }`.
3. **Per-page `metadata`** (or `generateMetadata`) with unique title, description and canonical on `/`, `/pricing`, `/docs`,
   `/blogs` and every new page. Titles about 50 to 60 characters; descriptions about 150 to 160.
4. **`app/robots.ts`**: allow `/`; disallow `/studio`, `/admin`, `/api/`, `/auth/`; allow the AI crawlers you want; add the
   sitemap URL.
5. **`app/sitemap.ts`**: only canonical, indexable, 200-status URLs with honest `lastModified`. Use sitemap generators per
   locale later (`generateSitemaps`).
6. **`app/opengraph-image`** (or a static 1200x630 PNG): a captioned frame from the demo clip.
7. **Home page changes**:
   - H1 containing "captions" (for example "Auto captions for every clip, in six languages").
   - Replace scroll buttons with `<a href>` links.
   - Move static sections to server components; keep only interactive pieces client-side.
   - Add a real product screenshot or short demo video using `next/image` with descriptive `alt`.
   - Add an on-page FAQ (8 to 10 real questions) and show the real pricing.
8. **JSON-LD** (server-rendered `<script type="application/ld+json">`): `Organization` and `WebSite` on the home page,
   `SoftwareApplication` (with `offers` that match the pricing page exactly), `FAQPage` on pages with a visible FAQ,
   `BreadcrumbList` on deep pages, `Article` on blog posts. **Do not add `aggregateRating` until you have real reviews**;
   fake ratings risk a manual action.
9. **Internationalisation**: use `/de/...`, `/fr/...` paths (not cookies or auto-detect), a translated page per language,
   `alternates.languages` for hreflang, and a self-referencing canonical on each.
10. **Performance**: `next/font` for fonts, `next/image` for images, compress the demo video, watch Core Web Vitals in
    Vercel and Search Console. The caption font files in `public/fonts/captions` are large: do not load them on marketing
    pages that do not preview them.
11. **Fill or hide stubs**: until `/docs` and `/blogs` have real articles, set `robots: { index: false }` on them.
12. **Search Console and Bing Webmaster Tools**: verify the domain with a DNS record (Cloudflare or Vercel DNS), submit
    `/sitemap.xml`, and use URL Inspection on the home page. Bing matters because ChatGPT search draws on Bing's index (per
    secondary sources). IndexNow can be added later.

Note: this checkout has no `node_modules/next`, so the Next.js docs bundled with the package could not be read. Check the
metadata, sitemap and robots file conventions against the docs for the version you install.

---

## 7. Phased roadmap

| Phase | When | Work | Done when |
| --- | --- | --- | --- |
| 0. Foundations | week 1 | Items 1 to 6 and 11 to 12 of section 6; Search Console and Bing set up | Home page indexed; sitemap accepted |
| 1. Core pages | weeks 2 to 3 | Home rewrite, `/pricing`, tool landing page, FAQ, JSON-LD, demo video, trust pages | All pass Rich Results test; Lighthouse performance above 90 |
| 2. Language and style | weeks 3 to 6 | 5 native language pages, `/styles` index and 9 style pages | Pages indexed; impressions appear in Search Console |
| 3. Comparison and blog | weeks 6 to 10 | 3 to 5 alternatives pages, 5 to 10 posts, EAA explainer | First clicks on long-tail queries |
| 4. Launch and links | weeks 6 to 12 | Product Hunt, Uneed, AlternativeTo, SaaSHub, review requests, creator outreach | 10 or more real referring domains |
| 5. Iterate | monthly | Refresh dated numbers, prune pages with no impressions, expand what works | Rising non-brand clicks |

---

## 8. Metrics

Track monthly: indexed pages and sitemap errors (Search Console), impressions and clicks for non-brand queries, average
position of the 15 target keywords, referring domains, signups from organic search (tag with UTM or analytics), and
whether Sublimer is cited in ChatGPT, Perplexity and Google AI answers for 10 test questions (check by hand).

Targets are not predicted here because no baseline or volume data exists. Set them after the first month of Search Console data.

---

## 9. Open questions (your decisions)

1. **Canonical host**: apex or www?
2. **Languages first**: which of the six captions languages do you want written first, and who will review native copy?
3. **Claims**: where are files processed and stored (needed for any GDPR or "EU" claim)? What is the real accuracy per language?
4. **Free plan**: confirm 5 caption videos/month is final before it goes into schema and comparison pages.
5. **Blog and docs**: are you writing them, or should drafts be prepared for your review?
6. **Keyword tools**: do you have, or want, an Ahrefs, Semrush or Keyword Planner account to replace the guesses above?

---

## 10. Sources

Competitor pages fetched 2026-12-20: [Submagic](https://www.submagic.co), [Submagic sitemap](https://www.submagic.co/sitemap.xml),
[Submagic robots.txt](https://www.submagic.co/robots.txt), [Submagic pricing](https://www.submagic.co/pricing),
[Submagic vs Captions](https://submagic.co/alternatives/submagic-vs-captions),
[Submagic Opus Clip alternative](https://www.submagic.co/alternatives/opus-clip),
[Captions](https://www.captions.ai/), [Captions sitemap](https://www.captions.ai/sitemap.xml),
[Kapwing caption generator](https://www.kapwing.com/subtitles/caption-generator), [Kapwing robots.txt](https://www.kapwing.com/robots.txt),
[VEED auto subtitle generator](https://www.veed.io/tools/auto-subtitle-generator-online), [VEED robots.txt](https://www.veed.io/robots.txt),
[OpusClip](https://www.opus.pro/), [OpusClip caption roundup](https://www.opus.pro/blog/best-auto-caption-generators-for-videos),
[CapCut subtitles](https://www.capcut.com/tools/add-subtitles-to-video),
[Descript on CapCut captions](https://www.descript.com/blog/article/capcut-captions-arent-free-anymore-heres-a-better-option),
[Zubtitle pricing](https://zubtitle.com/pricing), [Vizard pricing](https://vizard.ai/pricing).

Search results used (vendor and blog sources, treat as secondary):
[Caption tool comparisons](https://reap.video/blog/top-ai-captioning-tools-in-2026),
[Next.js SEO checklist](https://dev.to/vishall/nextjs-seo-checklist-for-2026-12-fixes-for-the-app-router-akk),
[SEO for Next.js SaaS](https://citeclip.com/blog/seo-for-nextjs-saas-app-router-checklist),
[Google SEO starter guide](https://developers.google.com/search/docs/fundamentals/seo-starter-guide),
[Google JavaScript SEO basics](https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics),
[llms.txt data from 300,000 domains](https://geolinks.ai/blog/llms-txt-honest-data-2026/),
[Scaled content abuse explained](https://gmkdigital.com/insights/scaled-content-abuse),
[Programmatic SEO guide](https://blog.capgo.ai/programmatic-seo-guide/),
[Kapwing EAA checklist](https://www.kapwing.com/blog/european-accessibility-act-eaa-compliance-checklist/),
[Wistia on the EAA](https://wistia.com/blog/european-accessibility-act),
[German subtitle tool comparison](https://www.happyscribe.com/de/blog/die-5-besten-untertitelgeneratoren-2026),
[SaaS directories](https://www.listyourproject.com/blog/saas-launch-checklist-directory-platforms-you-need-at-every-stage-in-2026/),
[Startup directories tested](https://oneup.today/startup-directories),
[Captioning market (Global Market Insights)](https://www.gminsights.com/industry-analysis/captioning-and-subtitling-solutions-market),
[AI subtitle market (Next MSC)](https://www.nextmsc.com/report/ai-subtitle-generation-market-ic5302).
