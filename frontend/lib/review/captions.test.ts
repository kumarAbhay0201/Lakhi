import { describe, expect, it } from "vitest";
import { buildAss, DEFAULT_LOOK, editWord, lineEnd, type Line } from "./captions";

const lines: Line[] = [
  { id: 1, words: [{ text: "Minimalist", start: 0, end: 0.6 }, { text: "stays", start: 0.6, end: 1 }] },
  { id: 2, words: [{ text: "8%.", start: 1.05, end: 1.5 }] },
];

describe("captions", () => {
  it("keeps the time when a word is replaced", () => {
    expect(editWord(lines, 1, 1, "states")[0].words[1]).toEqual({ text: "states", start: 0.6, end: 1 });
  });

  it("splits the time when one word becomes two", () => {
    const [a, b] = editWord(lines, 2, 0, "eight percent")[1].words;
    expect(a.start).toBe(1.05);
    expect(b.end).toBeCloseTo(1.5);
    expect(a.end).toBe(b.start);
  });

  it("removes a line with no words left", () => {
    expect(editWord(lines, 2, 0, "  ")).toHaveLength(1);
  });

  it("never overlaps the next line", () => {
    expect(lineEnd(lines, 0)).toBe(1.05);
  });

  it("does not let caption text inject markup", () => {
    const ass = buildAss(editWord(lines, 2, 0, "{\\an8}hi"), DEFAULT_LOOK);
    expect(ass).toContain("(/an8)hi");
  });

  it("colours one word at a time in the highlight style", () => {
    const ass = buildAss(lines, { ...DEFAULT_LOOK, style: "highlight" });
    expect(ass.match(/^Dialogue/gm)).toHaveLength(3);
  });
});
