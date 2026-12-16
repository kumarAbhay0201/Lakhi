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
  lines.forEach((line, i) => {
    const end = lineEnd(lines, i);
    const words = line.words.map((w) => clean(w.text, s.uppercase));
    if (!s.highlight) {
      events.push(`Dialogue: 0,${stamp(lineStart(line))},${stamp(end)},Caption,${words.join(" ")}`);
      return;
    }
    line.words.forEach((word, k) => {
      const until = k + 1 < line.words.length ? line.words[k + 1].start : end;
      const text = words.map((t, j) => (j === k ? `{\\1c${s.highlight}&}${t}{\\r}` : t)).join(" ");
      events.push(`Dialogue: 0,${stamp(word.start)},${stamp(until)},Caption,${text}`);
    });
  });
  return [...header, ...events].join("\n") + "\n";
}

/**
 * Replace one word. Empty text deletes it (and the line, if it was the last word).
 * Several words share the old word's time in proportion to their length.
 */
export function editWord(lines: Line[], lineId: number, index: number, text: string): Line[] {
  return lines.flatMap((line) => {
    if (line.id !== lineId) return [line];
    const old = line.words[index];
    const parts = text.trim().split(/\s+/).filter(Boolean).map((p) => p.slice(0, MAX_WORD_LENGTH));
    const total = parts.reduce((n, p) => n + p.length, 0);
    let at = old.start;
    const replacement = parts.map((part) => {
      const start = at;
      at += ((old.end - old.start) * part.length) / total;
      return { text: part, start, end: at };
    });
    const words = [...line.words.slice(0, index), ...replacement, ...line.words.slice(index + 1)];
    return words.length ? [{ ...line, words }] : [];
  });
}
