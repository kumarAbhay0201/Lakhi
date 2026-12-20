import { describe, expect, it } from "vitest";
import { captionPercent, exportPercent, UPLOAD_SHARE } from "./progress";

describe("captionPercent", () => {
  it("uses the first part of the bar for the upload", () => {
    expect(captionPercent("working", 0, null)).toBe(0);
    expect(captionPercent("working", 0.5, null)).toBe(UPLOAD_SHARE / 2);
    expect(captionPercent("working", 1, null)).toBe(UPLOAD_SHARE);
  });

  it("waits at the end of the upload share while queued", () => {
    expect(captionPercent("processing", 1, { status: "queued", progress: null })).toBe(UPLOAD_SHARE);
    expect(captionPercent("processing", 1, null)).toBe(UPLOAD_SHARE);
  });

  it("maps the worker's progress onto the rest, and stops at 99 until done", () => {
    expect(captionPercent("processing", 1, { status: "processing", progress: 0 })).toBe(UPLOAD_SHARE);
    expect(captionPercent("processing", 1, { status: "processing", progress: 50 })).toBe(60);
    expect(captionPercent("processing", 1, { status: "processing", progress: 100 })).toBe(99);
    expect(captionPercent("done", 1, { status: "succeeded", progress: 100 })).toBe(100);
  });

  it("ignores out of range input", () => {
    expect(captionPercent("working", 7, null)).toBe(UPLOAD_SHARE);
    expect(captionPercent("processing", 1, { status: "processing", progress: -5 })).toBe(UPLOAD_SHARE);
  });
});

describe("exportPercent", () => {
  it("starts small, follows the worker, and only finishes on success", () => {
    expect(exportPercent(null)).toBe(0);
    expect(exportPercent({ status: "queued", progress: null })).toBe(2);
    expect(exportPercent({ status: "processing", progress: 0 })).toBe(3);
    expect(exportPercent({ status: "processing", progress: 61 })).toBe(61);
    expect(exportPercent({ status: "processing", progress: 100 })).toBe(99);
    expect(exportPercent({ status: "succeeded", progress: 100 })).toBe(100);
  });
});
