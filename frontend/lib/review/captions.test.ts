import { describe, expect, it } from "vitest";
import { applyScript, buildAss, DEFAULT_LOOK, lineEnd, scriptText, STYLES, type Line, type StyleId } from "./captions";

const lines: Line[] = [
  { id: 1, words: [{ text: "Minimalist", start: 0, end: 0.6 }, { text: "stays", start: 0.6, end: 1 }] },
  { id: 2, words: [{ text: "8%.", start: 1.05, end: 1.5 }] },
];

describe("captions", () => {
  const words = (result: Line[]) => result.flatMap((l) => l.words);

  it("leaves an unedited script exactly as it was", () => {
    expect(applyScript(lines, scriptText(lines))).toEqual(lines);
  });

  it("keeps the time when a word is replaced", () => {
    expect(words(applyScript(lines, "Minimalist states 8%."))[1]).toEqual({ text: "states", start: 0.6, end: 1 });
  });

  it("splits the time when one word becomes two", () => {
    const [, , a, b] = words(applyScript(lines, "Minimalist stays eight percent"));
    expect(a.start).toBe(1.05);
    expect(b.end).toBeCloseTo(1.5);
    expect(a.end).toBe(b.start);
  });

  it("borrows time from the previous word for an added word", () => {
    const [a, b] = words(applyScript(lines, "Minimalist really stays 8%."));
    expect(a.end).toBe(b.start);
    expect(b.end).toBeCloseTo(0.6);
  });

  it("removes a line with no words left", () => {
    expect(applyScript(lines, "Minimalist stays")).toHaveLength(1);
  });

  it("handles two separate edits without moving the words between them", () => {
    const result = words(applyScript(lines, "Ordinary stays 7%."));
    expect(result.map((w) => w.start)).toEqual([0, 0.6, 1.05]);
  });

  it("never overlaps the next line", () => {
    expect(lineEnd(lines, 0)).toBe(1.05);
  });

  it("does not let caption text inject markup", () => {
    const ass = buildAss(applyScript(lines, "Minimalist stays {\\an8}hi"), DEFAULT_LOOK);
    expect(ass).toContain("(/an8)hi");
  });

  it("colours one word at a time in the highlight style", () => {
    const ass = buildAss(lines, { ...DEFAULT_LOOK, style: "highlight" });
    expect(ass.match(/^Dialogue/gm)).toHaveLength(3);
  });
});

describe("caption styles", () => {
  const sample: Line[] = [
    { id: 1, words: ["one", "two", "three", "four", "five"].map((text, i) => ({ text, start: i * 0.5, end: i * 0.5 + 0.4 })) },
    { id: 2, words: [{ text: "six", start: 3, end: 3.4 }] },
  ];
  const events = (ass: string) => ass.split("\n").filter((l) => l.startsWith("Dialogue:"));

  it("every style produces events", () => {
    for (const style of Object.keys(STYLES) as StyleId[]) {
      expect(events(buildAss(sample, { ...DEFAULT_LOOK, style })).length, style).toBeGreaterThan(0);
    }
  });

  it("shows three words at a time in the karaoke style, lighting one word", () => {
    const list = events(buildAss(sample, { ...DEFAULT_LOOK, style: "karaoke" }));
    expect(list).toHaveLength(6); // 3 words + 2 words + 1 word
    expect(list[0]).toContain("{\\1c&H00644DEB&}one{\\r} two three");
    expect(list[3]).toContain("{\\1c&H00644DEB&}four{\\r} five");
  });

  it("puts a blurred glow underneath crisp text for the neon style", () => {
    const list = events(buildAss(sample, { ...DEFAULT_LOOK, style: "neon" }));
    expect(list).toHaveLength(4); // glow + crisp, for each of the two lines
    expect(list[0]).toMatch(/^Dialogue: 0,.*\{\\blur14\\bord12\\1c&H00FFE500\}one two three four five$/);
    expect(list[1]).toMatch(/^Dialogue: 1,.*,one two three four five$/);
  });
});
