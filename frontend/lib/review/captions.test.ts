import { describe, expect, it } from "vitest";
import { applyScript, buildAss, DEFAULT_LOOK, lineEnd, scriptText, type Line } from "./captions";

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
