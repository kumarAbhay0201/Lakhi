"use client";

import Link from "next/link";
import type JASSUB from "jassub";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  applyScript, buildAss, lineEnd, lineStart, scriptText, STYLES,
  type Line, type Look, type PositionId, type SizeId, type StyleId,
} from "../../../lib/review/captions";

import ExportDialog, { type ExportProgress, type ExportState } from "./ExportDialog";

export type ExportResult = { ok: true; url: string } | { ok: false; message: string };
export type Project = { name: string; duration: number; look: Look; lines: Line[] };
export type Snapshot = { lines: Line[]; look: Look };

const FONTS = Object.values(STYLES).map((s) => `/fonts/captions/${s.file}`);

const ICONS = {
  play: <path d="M8 5.5v13l11-6.5z" fill="currentColor" stroke="none" />,
  pause: <path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z" fill="currentColor" stroke="none" />,
  undo: <path d="M9 7 4 12l5 5M4.5 12H14a5.5 5.5 0 0 1 0 11" transform="translate(0 -3)" />,
  redo: <path d="m15 7 5 5-5 5M19.5 12H10a5.5 5.5 0 0 0 0 11" transform="translate(0 -3)" />,
};

function Icon({ name }: { name: keyof typeof ICONS }) {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ICONS[name]}
    </svg>
  );
}

// The preview draws for the frame on screen, so seek to the first frame at or after a word starts.
const FPS = 30;
const frameAt = (seconds: number) => Math.ceil(seconds * FPS) / FPS + 0.001;

const clock = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export default function ReviewRoom({
  project, videoUrl, onSave, onExport, saveState,
}: {
  project: Project;
  videoUrl: string;
  onSave: (snapshot: Snapshot) => void;
  /** Runs the export. `report` moves the progress ring; the result decides which message the popup shows. */
  onExport: (report: (progress: ExportProgress) => void) => Promise<ExportResult>;
  saveState?: string;
}) {
  const [history, setHistory] = useState<Snapshot[]>([{ lines: project.lines, look: project.look }]);
  const [at, setAt] = useState(0);
  const { lines, look } = history[at];
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(project.duration);
  const [playing, setPlaying] = useState(false);
  const [draft, setDraft] = useState<string | null>(null); // the script while it has the cursor
  const script = useRef<HTMLTextAreaElement>(null);
  const lastTyped = useRef(0);
  const [zoom, setZoom] = useState(140); // timeline pixels per second
  const [notice, setNotice] = useState("");
  const [exporting, setExporting] = useState(false);
  const [dialog, setDialog] = useState<ExportState | null>(null);

  async function runExport() {
    setExporting(true);
    video.current?.pause();
    setDialog({ kind: "running", percent: 0, label: "Saving your edits" });
    try {
      const result = await onExport((p) => setDialog({ kind: "running", ...p }));
      setDialog(result.ok ? { kind: "done", url: result.url } : { kind: "error", message: result.message });
    } catch {
      setDialog({ kind: "error", message: "Export failed. Please try again." });
    } finally {
      setExporting(false);
    }
  }

  const video = useRef<HTMLVideoElement>(null);
  const picture = useRef<HTMLCanvasElement>(null);
  const renderer = useRef<JASSUB | null>(null);
  const track = useRef("");
  const scroller = useRef<HTMLDivElement>(null);
  const ass = useMemo(() => buildAss(lines, look), [lines, look]);
  track.current = ass;

  // Captions are drawn by libass (the engine FFmpeg uses) on a canvas over the clean video.
  useEffect(() => {
    let disposed = false;
    let instance: JASSUB | null = null;
    (async () => {
      const { default: Jassub } = await import("jassub");
      if (disposed || !video.current) return;
      instance = new Jassub({ video: video.current, subContent: track.current, fonts: FONTS, queryFonts: false });
      await instance.ready;
      if (disposed) return;
      renderer.current = instance;
      await instance.renderer.setTrack(track.current);
      await instance.resize(true);
    })().catch((e) => {
      console.error("caption preview failed", e);
      setNotice("The caption preview couldn't start in this browser.");
    });
    return () => {
      disposed = true;
      renderer.current = null;
      void instance?.destroy().catch(() => undefined);
    };
  }, []);

  useEffect(() => {
    const instance = renderer.current;
    if (!instance) return;
    void (async () => {
      await instance.renderer.setTrack(ass);
      await instance.resize(true);
    })();
  }, [ass]);

  useEffect(() => onSave(history[at]), [history, at, onSave]);

  // Some graphics drivers show a black rectangle for a playing <video> (sound and captions still
  // work). Painting each frame onto a canvas does not depend on that hardware video layer.
  const paint = useCallback(() => {
    const el = video.current;
    const canvas = picture.current;
    if (!el || !canvas || el.readyState < 2) return;
    canvas.getContext("2d")?.drawImage(el, 0, 0, canvas.width, canvas.height);
  }, []);

  // Smooth playhead and picture while playing.
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const tick = () => {
      setTime(video.current?.currentTime ?? 0);
      paint();
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, paint]);

  // Keep the playhead in view on the timeline.
  useEffect(() => {
    const box = scroller.current;
    if (!box) return;
    const x = time * zoom;
    if (x < box.scrollLeft + 40 || x > box.scrollLeft + box.clientWidth - 80) box.scrollLeft = Math.max(0, x - 120);
  }, [time, zoom]);

  const seek = useCallback((t: number) => {
    if (!video.current) return;
    video.current.currentTime = Math.max(0, Math.min(t, duration));
    setTime(video.current.currentTime);
  }, [duration]);

  const toggle = useCallback(() => {
    const el = video.current;
    if (!el) return;
    if (el.paused) void el.play();
    else el.pause();
  }, []);

  const commit = (next: Snapshot) => {
    lastTyped.current = 0;
    setDraft(null);
    setHistory((h) => [...h.slice(0, at + 1), next]);
    setAt(at + 1);
  };
  const undo = useCallback(() => { lastTyped.current = 0; setDraft(null); setAt((i) => Math.max(0, i - 1)); }, []);
  const redo = useCallback(() => { lastTyped.current = 0; setDraft(null); setAt((i) => Math.min(history.length - 1, i + 1)); }, [history.length]);

  /** A burst of typing is one undo step, always worked out from the captions before the burst. */
  function type(value: string) {
    setDraft(value);
    video.current?.pause();
    const now = Date.now();
    const sameBurst = now - lastTyped.current < 1000 && at > 0 && at === history.length - 1;
    lastTyped.current = now;
    const base = history[sameBurst ? at - 1 : at];
    const next = { look, lines: applyScript(base.lines, value) };
    if (!next.lines.length) return; // an empty script keeps the last captions until something is typed
    setHistory((h) => [...h.slice(0, sameBurst ? at : at + 1), next]);
    if (!sameBurst) setAt(at + 1);
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement).closest("input, select, textarea, button");
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !typing) {
        e.preventDefault();
        (e.shiftKey ? redo : undo)();
      } else if (e.code === "Space" && !typing) {
        e.preventDefault();
        toggle();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle, undo, redo]);

  const text = draft ?? scriptText(lines);
  const flat = useMemo(() => lines.flatMap((l) => l.words), [lines]);
  const activeLine = lines.findIndex((l, i) => time >= lineStart(l) && time < lineEnd(lines, i));
  const activeWord = flat.reduce((found, w, i) => (time >= w.start && time < w.end + 0.15 ? i : found), -1);
  // Words and the spaces between them, so the highlight layer lines up with the typed text.
  const tokens = useMemo(() => text.split(/(\s+)/), [text]);

  /** Start and end character of the n-th word in the script. */
  function rangeOf(first: number, last: number): [number, number] {
    let at = 0;
    let n = -1;
    let from = 0;
    for (const token of tokens) {
      if (token.trim()) {
        n += 1;
        if (n === first) from = at;
        if (n === last) return [from, at + token.length];
      }
      at += token.length;
    }
    return [from, at];
  }

  /** Clicking in the script moves the video to that word. */
  function seekToCaret() {
    const el = script.current;
    if (!el || el.selectionStart !== el.selectionEnd) return;
    const index = el.value.slice(0, el.selectionStart).split(/\s+/).filter(Boolean).length;
    const inside = /\S$/.test(el.value.slice(0, el.selectionStart));
    const word = flat[Math.min(flat.length - 1, inside ? index - 1 : index)];
    if (word) seek(frameAt(word.start));
  }

  /** Clicking a timeline block selects its words in the script. */
  function selectLine(index: number) {
    video.current?.pause();
    seek(frameAt(lineStart(lines[index])));
    const first = lines.slice(0, index).reduce((n, l) => n + l.words.length, 0);
    const [from, to] = rangeOf(first, first + lines[index].words.length - 1);
    script.current?.focus();
    script.current?.setSelectionRange(from, to);
  }

  return (
    <div className="rr">
      <header className="rr-top">
        <Link className="st-brand" href="/studio">
          <span className="brand-logo" aria-hidden="true"><img src="/sublime_logo_icon.png" alt="" /></span>
          <span className="st-brand-name">Sublimer</span>
          <span className="st-brand-sep" aria-hidden="true">/</span>
          <span className="st-brand-page">Studio</span>
          <span className="st-brand-sep" aria-hidden="true">/</span>
          <span className="rr-name">{project.name}</span>
        </Link>
        <div className="rr-top-actions">
          <span className="rr-saved st-mono">{notice || saveState || "Saved"}</span>
          <button className="rr-btn rr-icon" onClick={undo} disabled={at === 0} title="Undo (Ctrl+Z)" aria-label="Undo"><Icon name="undo" /></button>
          <button className="rr-btn rr-icon" onClick={redo} disabled={at === history.length - 1} title="Redo (Ctrl+Shift+Z)" aria-label="Redo"><Icon name="redo" /></button>
          <button className="rr-btn rr-primary" disabled={exporting} onClick={() => void runExport()}>{exporting ? "Exporting…" : "Export"}</button>
        </div>
      </header>

      <section className="rr-script" aria-label="Script">
        <h2 className="rr-title">Script</h2>
        <div className="rr-script-body">
          <div className="rr-doc">
            <div className="rr-doc-marks" aria-hidden="true">
              {tokens.map((token, i) => {
                const n = tokens.slice(0, i + 1).filter((t) => t.trim()).length - 1;
                return token.trim() && n === activeWord ? <mark key={i}>{token}</mark> : <span key={i}>{token}</span>;
              })}
              {"\n "}
            </div>
            <textarea
              ref={script}
              value={text}
              aria-label="Caption script"
              onChange={(e) => type(e.target.value)}
              onFocus={() => setDraft(text)}
              onBlur={() => { setDraft(null); lastTyped.current = 0; }}
              onClick={seekToCaret}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && ["z", "y"].includes(e.key.toLowerCase())) {
                  e.preventDefault();
                  if (e.shiftKey || e.key.toLowerCase() === "y") redo();
                  else undo();
                }
              }}
            />
          </div>
        </div>
      </section>

      <section className="rr-styles" aria-label="Caption style">
        <h2 className="rr-title">Style</h2>
        <div className="rr-style-list">
          {(Object.keys(STYLES) as StyleId[]).map((id) => (
            <button
              key={id}
              className={`rr-style rr-style-${id}${look.style === id ? " on" : ""}`}
              aria-pressed={look.style === id}
              onClick={() => commit({ lines, look: { ...look, style: id } })}
            >
              <span className="rr-style-sample">{STYLES[id].highlight ? <>Aa <i>Bb</i></> : "Aa Bb"}</span>
              <small>{STYLES[id].label}</small>
            </button>
          ))}
        </div>
        <h3 className="rr-title">Size</h3>
        <div className="rr-seg">
          {(["s", "m", "l"] as SizeId[]).map((id) => (
            <button key={id} className={look.size === id ? "on" : ""} aria-pressed={look.size === id} onClick={() => commit({ lines, look: { ...look, size: id } })}>
              {id.toUpperCase()}
            </button>
          ))}
        </div>
        <h3 className="rr-title">Position</h3>
        <div className="rr-seg">
          {(["top", "middle", "bottom"] as PositionId[]).map((id) => (
            <button key={id} className={look.position === id ? "on" : ""} aria-pressed={look.position === id} onClick={() => commit({ lines, look: { ...look, position: id } })}>
              {id[0].toUpperCase() + id.slice(1)}
            </button>
          ))}
        </div>
      </section>

      <section className="rr-stage" aria-label="Preview">
        <div className="rr-frame">
          <video
            ref={video}
            src={videoUrl}
            playsInline
            preload="auto"
            onClick={toggle}
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onSeeked={(e) => { setTime(e.currentTarget.currentTime); paint(); }}
            onLoadedData={paint}
            onLoadedMetadata={(e) => setDuration(e.currentTarget.duration)}
          />
          <canvas ref={picture} className="rr-picture" width={720} height={1280} aria-hidden="true" />
        </div>
      </section>

      <section className="rr-timeline" aria-label="Timeline">
        <div className="rr-controls">
          <button className="rr-btn rr-icon" onClick={toggle} title="Play or pause (Space)" aria-label={playing ? "Pause" : "Play"}><Icon name={playing ? "pause" : "play"} /></button>
          <span className="st-mono">{clock(time)} / {clock(duration)}</span>
          <label className="rr-zoom">Zoom <input type="range" min={60} max={320} value={zoom} onChange={(e) => setZoom(Number(e.target.value))} /></label>
        </div>
        <div className="rr-scroll" ref={scroller}>
          <div
            className="rr-tracks"
            style={{ width: duration * zoom + 40 }}
            onClick={(e) => seek((e.clientX - e.currentTarget.getBoundingClientRect().left) / zoom)}
          >
            <div className="rr-ruler st-mono">
              {Array.from({ length: Math.floor(duration) + 1 }, (_, s) => (
                <span key={s} style={{ left: s * zoom }}>{s % (zoom < 100 ? 5 : 2) === 0 ? clock(s) : ""}</span>
              ))}
            </div>
            <div className="rr-captions">
              {lines.map((line, i) => (
                <button
                  key={line.id}
                  className={`rr-block${i === activeLine ? " on" : ""}`}
                  style={{ left: lineStart(line) * zoom, width: Math.max(6, (lineEnd(lines, i) - lineStart(line)) * zoom - 2) }}
                  title={line.words.map((w) => w.text).join(" ")}
                  onClick={(e) => { e.stopPropagation(); selectLine(i); }}
                >
                  {line.words.map((w) => w.text).join(" ")}
                </button>
              ))}
            </div>
            <i className="rr-playhead" style={{ left: time * zoom }} />
          </div>
        </div>
      </section>

      {dialog ? <ExportDialog state={dialog} onStay={() => setDialog(null)} /> : null}
    </div>
  );
}
