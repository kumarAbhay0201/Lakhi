import { describe, expect, it } from "vitest";
import { checkClips, DEFAULT_LIMITS, guessLanguage, uploadName } from "./rules";

const MB = 1024 * 1024;
const clip = (name: string, size = 10 * MB, durationSeconds: number | null = 30) => ({ name, size, durationSeconds });

describe("uploadName", () => {
  it("names clips by position and keeps the extension lower-case", () => {
    expect(uploadName(0, "IMG_0001.MOV")).toBe("1.mov");
    expect(uploadName(9, "holiday.mp4")).toBe("10.mp4");
  });
});

describe("checkClips", () => {
  it("accepts a normal batch", () => {
    const r = checkClips([clip("a.mp4"), clip("b.mov")]);
    expect(r.ok).toBe(true);
    expect(r.totalSeconds).toBe(60);
  });
  it("needs at least one clip and at most ten", () => {
    expect(checkClips([]).ok).toBe(false);
    const eleven = Array.from({ length: 11 }, (_, i) => clip(`${i}.mp4`, MB, 5));
    expect(checkClips(eleven).general.join()).toMatch(/At most 10/);
    expect(checkClips(eleven.slice(0, 10)).ok).toBe(true);
  });
  it("allows exactly 180 s and rejects more", () => {
    expect(checkClips([clip("a.mp4", MB, 90), clip("b.mp4", MB, 90)]).ok).toBe(true);
    expect(checkClips([clip("a.mp4", MB, 90), clip("b.mp4", MB, 91)]).ok).toBe(false);
  });
  it("does not block a clip whose length could not be read", () => {
    const r = checkClips([clip("a.mp4", MB, null)]);
    expect(r.ok).toBe(true);
    expect(r.unknownDurations).toBe(1);
  });
  it("flags the unsupported, empty and oversized files individually", () => {
    const r = checkClips([clip("a.exe"), clip("b.mp4", 0), clip("c.mp4", DEFAULT_LIMITS.max_clip_bytes + 1), clip("d.mp4")]);
    expect(r.perClip.map((p) => p !== null)).toEqual([true, true, true, false]);
    expect(r.ok).toBe(false);
  });
  it("limits the total size", () => {
    const big = DEFAULT_LIMITS.max_clip_bytes;
    expect(checkClips([clip("a.mp4", big), clip("b.mp4", big), clip("c.mp4", big), clip("d.mp4", big)]).ok).toBe(false);
  });
  it("matches extensions case-insensitively", () => {
    expect(checkClips([clip("A.MP4")]).ok).toBe(true);
  });
});

describe("guessLanguage", () => {
  it("uses the browser language when we support it, else English", () => {
    expect(guessLanguage("de-AT")).toBe("de");
    expect(guessLanguage("ja-JP")).toBe("en");
    expect(guessLanguage(undefined)).toBe("en");
  });
});
