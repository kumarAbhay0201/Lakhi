# Review room plan: hands-on caption editing

Written 2026-12-16. Status: proposal for review. Nothing here is built.

## 1. The idea

After **Make captions** finishes, the user lands in a review room, checks the captions against the video, fixes any
word, picks a caption style and exports. This also answers what the **Edit** button on a tile does: it reopens that
video in the review room.

Route: `/studio/reviewroom/[videoId]` (the id is needed so a reload or the Edit button opens the right video).

## 2. Layout (desktop)

```
+---------------------------------------------------------------------------+
| Sublimer / Studio / <project name>                 [Saved]  [Export]  (me) |
+---------------------+------------------+----------------------------------+
| 1. SCRIPT           | 2. STYLES        |                                  |
|                     |                  |                  +-----------+   |
| The better glycolic |  [ Clean ]       |                  |           |   |
| acid isn't the one  |  [ Bold pop ]    |                  |  VIDEO    |   |
| you think.          |  [ Highlight ]   |                  |  9:16     |   |
| Minimalist states   |  [ Boxed ]       |                  |  + live   |   |
| 8%. ...             |  [ Minimal ]     |                  |  captions |   |
|                     |  Size / Position |                  +-----------+   |
+---------------------+------------------+----------------------------------+
| > 00:07 / 00:31  |ruler|..playhead..                                      |
| captions  [The better] [glycolic acid] [isn't the one] [you think.] ...   |
+---------------------------------------------------------------------------+
```

Far left: script. Second: styles. Right: video. Bottom, full width: timeline. On a phone: video on top, then tabs
(Script / Styles), with a short scrolling timeline.

## 3. Behaviour

### Script
- Words only, no timestamps, flowing as sentences. Each word still carries its hidden start and end time.
- Click a word: the video jumps there. The word being spoken is highlighted during playback.
- Edit a word: it keeps its time. Delete a word: its time is dropped. Typing two words in place of one splits the
  time between them.
- Undo and redo. Changes save automatically after a short pause.

### Styles (first five)
| Preset | Look | Font (free licence) |
| --- | --- | --- |
| Clean | White, thin black outline (today's look) | Inter |
| Bold pop | Large uppercase, heavy outline | Anton |
| Highlight | The spoken word changes colour | Montserrat |
| Boxed | Text on a solid box | Poppins |
| Minimal | Small, soft shadow | Inter |

Plus two controls: **size** (S, M, L) and **position** (top, middle, bottom). Position matters: our first test
overlapped a title that was already in the video.

### Video and timeline
- The video shown is the **clean one with no captions**; captions are drawn on top in the browser, so an edit or a
  style change appears at once with no re-render.
- Timeline v1: caption blocks, playhead, click to seek, click a block to edit it, zoom.
- Timeline v2: drag block edges to fix timing; split and merge blocks.
- Not planned: cutting or trimming the video itself. This is a caption editor, not a full video editor.

## 4. The new flow

1. Make captions: the worker joins the clips, converts to 1080x1920, transcribes, and saves the **clean video** and
   the **word list with timings**. It does not burn captions yet.
2. The page moves to the review room (if the user left, the tile opens it).
3. The user edits words and style; only text and settings are saved.
4. **Export**: the worker burns the captions once and saves the finished MP4 for download.

Burning only on Export avoids rendering a video that is about to be changed (about 20 s saved on a 31 s clip).

## 5. What has to change

### Database (migration `0004`, `dev` first)
- `videos`: add `base_object_key` (the clean video) and `title`; the finished-file columns become empty until the
  first export.
- New `video_captions`: `video_id`, `words` (JSON), `style` (JSON), `revision`, `exported_revision`.

### Backend
- `GET /api/v1/videos/{id}/captions`: words, style, revision, link to the clean video.
- `PUT /api/v1/videos/{id}/captions`: save. Rejects an old revision (two tabs), and limits word count, word length
  and payload size; only known style values.
- `POST /api/v1/videos/{id}/export`: queue a render job (`feature_code = 'render'`).
- Matching rewrites in `vercel.json`. Another user's video answers 404, as now.
- Deleting an old video (keep latest 5) must delete the clean file, the export and the captions.

### Worker
- Save word timings (today `caption.py` only returns the lines).
- Two job kinds: *prepare* (join, convert, transcribe) and *render* (burn captions with the chosen style).

### Frontend
- Review room page: script, style panel, player, timeline.
- After processing, redirect; on tiles, **Edit** opens the room and **Download** gives the latest export.

## 6. The risk to settle first: preview must match export

A preview drawn with ordinary web styling will not wrap or outline text exactly like FFmpeg. Recommended: draw the
preview with **JASSUB** (the same subtitle engine, libass, running in the browser) from the same subtitle file and
the same font files the worker uses. Spike this before building the screens: one style, one video, compare a browser
frame with an exported frame. Fallback: an HTML overlay that is close but not exact.

## 7. Limits and cost

- One **Make captions** costs one of the 5 monthly videos. Editing is free.
- Exports do not use that quota, but cap them (for example 10 per video) so rendering cannot be abused.
- Storage roughly doubles: clean video plus export for each of the 5 kept videos.
- Gemini checking (not decided) would run at the end of *prepare* and show its suggestions highlighted in the
  script, for the user to accept or reject.

## 8. Build order

| Step | Work | Done when |
| --- | --- | --- |
| 1 | Preview-match spike (section 6) | Browser and exported frames look the same |
| 2 | Migration, captions API, tests | Words can be read and saved on `dev` |
| 3 | Worker *prepare* connected to the queue | Make captions on `/studio` creates a project |
| 4 | Review room: player, script, styles | An edited word shows on the video at once |
| 5 | Export (*render*) and download | The downloaded MP4 matches the preview |
| 6 | Timeline v1 | Click a block, the video seeks and the word is selected |
| 7 | Timeline v2, Gemini suggestions | Later |

## 9. Decisions needed

1. Burn captions only on **Export** (recommended), or also make a default captioned video straight away?
2. Are the five styles and the size and position controls right?
3. Is timeline v1 (seek and select, no dragging) enough for the first release? (Recommended: yes.)
4. Should Gemini suggestions be part of the first release or come after? (Recommended: after.)
