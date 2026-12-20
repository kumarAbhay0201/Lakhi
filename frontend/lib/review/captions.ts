import spec from "./caption-styles.json";

export type Word = { text: string; start: number; end: number };
export type Line = { id: number; words: Word[] };
export type StyleId = keyof typeof spec.styles;
export type SizeId = keyof typeof spec.sizes;
export type PositionId = keyof typeof spec.positions;
export type Look = { style: StyleId; size: SizeId; position: PositionId };

export const STYLES = spec.styles;
export const DEFAULT_LOOK: Look = { style: "clean", size: "m", position: "bottom" };
export const MAX_WORD_LENGTH = 40;

export function lineStart(line: Line): number {
  return line.words[0].start;
}

/** A caption stays a moment after its last word, but never overlaps the next one. */
export function lineEnd(lines: Line[], index: number): number {
  const words = lines[index].words;
  const end = words[words.length - 1].end + 0.15;
  const next = lines[index + 1];
  return next ? Math.min(end, lineStart(next)) : end;
}

function stamp(seconds: number): string {
  const cs = Math.max(0, Math.round(seconds * 100));
  const two = (n: number) => String(n).padStart(2, "0");
  return `${Math.floor(cs / 360000)}:${two(Math.floor(cs / 6000) % 60)}:${two(Math.floor(cs / 100) % 60)}.${two(cs % 100)}`;
}

/** Braces and backslashes are ASS markup; caption text must not be able to inject it. */
function clean(text: string, uppercase: boolean): string {
  const safe = text.replace(/\{/g, "(").replace(/\}/g, ")").replace(/\\/g, "/").replace(/\s+/g, " ");
  return uppercase ? safe.toUpperCase() : safe;
}

/** The subtitle file. worker/review.py builds the same text, so preview and export match. */
export function buildAss(lines: Line[], look: Look): string {
  const s = STYLES[look.style];
  const place = spec.positions[look.position];
  const size = Math.round(s.size * spec.sizes[look.size]);
  const header = [
    "[Script Info]", "ScriptType: v4.00+", `PlayResX: ${spec.width}`, `PlayResY: ${spec.height}`, "WrapStyle: 0",
    "ScaledBorderAndShadow: yes", "",
    "[V4+ Styles]",
    "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
    `Style: Caption,${s.font},${size},${s.primary},${s.outlineColour},${s.back},${s.borderStyle},${s.outline},${s.shadow},${place.alignment},90,90,${place.marginV},1`,
    "", "[Events]", "Format: Layer, Start, End, Style, Text",
  ];
  const events: string[] = [];
  // A glow is a blurred, thicker copy underneath (layer 0); the crisp text sits on top (layer 1).
  const emit = (from: number, to: number, text: string) => {
    if (s.glow) {
      events.push(`Dialogue: 0,${stamp(from)},${stamp(to)},Caption,{\\blur${s.glow}\\bord${s.outline * 3}\\1c${s.outlineColour}}${text}`);
    }
    events.push(`Dialogue: ${s.glow ? 1 : 0},${stamp(from)},${stamp(to)},Caption,${text}`);
  };
  lines.forEach((line, i) => {
    const end = lineEnd(lines, i);
    // Some styles show a few words at a time ("chunk"); the others show the whole line.
    const size = s.chunk || line.words.length;
    for (let first = 0; first < line.words.length; first += size) {
      const page = line.words.slice(first, first + size);
      const texts = page.map((w) => clean(w.text, s.uppercase));
      const pageEnd = first + size < line.words.length ? line.words[first + size].start : end;
      if (!s.highlight) {
        emit(page[0].start, pageEnd, texts.join(" "));
        continue;
      }
      page.forEach((word, k) => {
        const until = k + 1 < page.length ? page[k + 1].start : pageEnd;
        const text = texts.map((t, j) => (j === k ? `{\\1c${s.highlight}&}${t}{\\r}` : t)).join(" ");
        emit(word.start, until, text);
      });
    }
  });
  return [...header, ...events].join("\n") + "\n";
}

const PARAGRAPH_LINES = 9;
const MAX_SCRIPT_WORDS = 3000;

const lengthOf = (words: string[]) => words.reduce((n, w) => n + w.length, 0);

/** The script as a document: sentences grouped into paragraphs, no timestamps. */
export function scriptText(lines: Line[]): string {
  let out = "";
  let inParagraph = 0;
  lines.forEach((line, i) => {
    const text = line.words.map((w) => w.text).join(" ");
    if (i === 0) out = text;
    else if (inParagraph >= PARAGRAPH_LINES && /[.?!]$/.test(out)) {
      out += `\n\n${text}`;
      inParagraph = 0;
    } else out += ` ${text}`;
    inParagraph += 1;
  });
  return out;
}

type Placed = Word & { line: number };

/** Share the time from `start` to `end` between words, in proportion to their length. */
function spread(texts: string[], start: number, end: number, lineFor: (i: number) => number): Placed[] {
  let at = start;
  return texts.map((text, i) => {
    const from = at;
    at += ((end - start) * text.length) / lengthOf(texts);
    return { text, start: from, end: at, line: lineFor(i) };
  });
}

/**
 * Turn an edited script back into timed captions. Words that did not change keep their time;
 * changed words take the time of the words they replaced; added words borrow from the word before.
 */
export function applyScript(lines: Line[], script: string): Line[] {
  const old: Placed[] = lines.flatMap((l) => l.words.map((w) => ({ ...w, line: l.id })));
  const next = script.split(/\s+/).filter(Boolean).slice(0, MAX_SCRIPT_WORDS).map((w) => w.slice(0, MAX_WORD_LENGTH));
  if (!old.length || !next.length) return [];

  // Longest common subsequence: which words are untouched.
  const lcs = Array.from({ length: old.length + 1 }, () => new Array<number>(next.length + 1).fill(0));
  for (let i = old.length - 1; i >= 0; i--) {
    for (let j = next.length - 1; j >= 0; j--) {
      lcs[i][j] = old[i].text === next[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }

  const out: Placed[] = [];
  let gone: Placed[] = [];
  let added: string[] = [];
  const flush = (following?: Placed) => {
    if (added.length && gone.length) {
      const removed = gone;
      if (removed.length === added.length) {
        added.forEach((text, k) => out.push({ ...removed[k], text }));
      } else {
        out.push(...spread(added, removed[0].start, removed[removed.length - 1].end, (k) =>
          removed[Math.floor((k * removed.length) / added.length)].line));
      }
    } else if (added.length) {
      const before = out.pop();
      if (before) {
        out.push(...spread([before.text, ...added], before.start, before.end, () => before.line));
      } else if (following) {
        const shared = spread([...added, following.text], following.start, following.end, () => following.line);
        Object.assign(following, shared.pop());
        out.push(...shared);
      }
    }
    gone = [];
    added = [];
  };

  let i = 0;
  let j = 0;
  while (i < old.length || j < next.length) {
    if (i < old.length && j < next.length && old[i].text === next[j]) {
      const kept = { ...old[i] };
      flush(kept);
      out.push(kept);
      i++;
      j++;
    } else if (j >= next.length || (i < old.length && lcs[i + 1][j] >= lcs[i][j + 1])) {
      gone.push(old[i++]);
    } else {
      added.push(next[j++]);
    }
  }
  flush();

  // Group back into caption lines, splitting any line that grew too long.
  let freeId = Math.max(...lines.map((l) => l.id)) + 1;
  const result: Line[] = [];
  let source = Number.NaN;
  for (const { line, ...word } of out) {
    const current = result[result.length - 1];
    const full = current && (current.words.length >= 6 || lengthOf(current.words.map((w) => w.text)) + word.text.length > 32);
    if (!current || line !== source || full) {
      result.push({ id: current && line === source ? freeId++ : line, words: [word] });
      source = line;
    } else current.words.push(word);
  }
  return result;
}
