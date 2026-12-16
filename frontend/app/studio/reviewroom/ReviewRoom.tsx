"use client";

import Link from "next/link";
import type JASSUB from "jassub";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  buildAss, editWord, lineEnd, lineStart, MAX_WORD_LENGTH, STYLES,
  type Line, type Look, type PositionId, type SizeId, type StyleId,
} from "../../../lib/review/captions";

export type Project = { name: string; duration: number; look: Look; lines: Line[] };
type Snapshot = { lines: Line[]; look: Look };
type Selected = { lineId: number; index: number } | null;

const FONTS = Object.values(STYLES).map((s) => `/fonts/captions/${s.file}`);
const PARAGRAPH_LINES = 4;

const clock = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export default function ReviewRoom({
  project, videoUrl, onSave, onExport,
}: {
  project: Project;
  videoUrl: string;
  onSave: (snapshot: Snapshot) => void;
  onExport: () => string;
}) {
  const [history, setHistory] = useState<Snapshot[]>([{ lines: project.lines, look: project.look }]);
  const [at, setAt] = useState(0);
  const { lines, look } = history[at];
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(project.duration);
  const [playing, setPlaying] = useState(false);
  const [selected, setSelected] = useState<Selected>(null);
  const [draft, setDraft] = useState("");
  const [zoom, setZoom] = useState(140); // timeline pixels per second
  const [notice, setNotice] = useState("");

  const video = useRef<HTMLVideoElement>(null);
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

  // Smooth playhead while playing.
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const tick = () => {
      setTime(video.current?.currentTime ?? 0);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing]);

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
    setHistory((h) => [...h.slice(0, at + 1), next]);
    setAt(at + 1);
  };
  const undo = useCallback(() => setAt((i) => Math.max(0, i - 1)), []);
  const redo = useCallback(() => setAt((i) => Math.min(history.length - 1, i + 1)), [history.length]);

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

  function select(line: Line, index: number) {
    video.current?.pause();
    setSelected({ lineId: line.id, index });
    setDraft(line.words[index].text);
    seek(line.words[index].start + 0.01);
  }

  function finishEdit(cancel = false) {
    if (!selected) return;
    const word = lines.find((l) => l.id === selected.lineId)?.words[selected.index];
    setSelected(null);
    if (!cancel && word && draft.trim() !== word.text) {
      commit({ look, lines: editWord(lines, selected.lineId, selected.index, draft) });
    }
  }

  const activeLine = lines.findIndex((l, i) => time >= lineStart(l) && time < lineEnd(lines, i));
  const activeWord = activeLine < 0 ? -1 : lines[activeLine].words.reduce((found, w, i) => (time >= w.start ? i : found), 0);

  const paragraphs = useMemo(() => {
    const out: Line[][] = [];
    lines.forEach((line) => {
      const last = out[out.length - 1];
      const ended = last && /[.?!]$/.test(last[last.length - 1].words.at(-1)!.text);
      if (!last || (ended && last.length >= PARAGRAPH_LINES)) out.push([line]);
      else last.push(line);
    });
    return out;
  }, [lines]);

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
          <span className="rr-saved st-mono">{notice || "Saved"}</span>
          <button className="rr-btn" onClick={undo} disabled={at === 0} title="Undo (Ctrl+Z)">Undo</button>
          <button className="rr-btn" onClick={redo} disabled={at === history.length - 1} title="Redo (Ctrl+Shift+Z)">Redo</button>
          <button className="rr-btn rr-primary" onClick={() => setNotice(onExport())}>Export</button>
        </div>
      </header>

      <section className="rr-script" aria-label="Script">
        <p className="studio-label">Script <em>click a word to edit</em></p>
        <div className="rr-script-body">
          {paragraphs.map((para) => (
            <p key={para[0].id}>
              {para.map((line) =>
                line.words.map((word, i) => {
                  const editing = selected?.lineId === line.id && selected.index === i;
                  const speaking = activeLine >= 0 && lines[activeLine].id === line.id && activeWord === i;
                  return editing ? (
                    <input
                      key={`${line.id}-${i}`}
                      className="rr-word-input"
                      value={draft}
                      autoFocus
                      size={Math.max(2, draft.length)}
                      maxLength={MAX_WORD_LENGTH * 2}
                      aria-label="Edit word"
                      onChange={(e) => setDraft(e.target.value)}
                      onBlur={() => finishEdit()}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") finishEdit();
                        if (e.key === "Escape") finishEdit(true);
                      }}
                    />
                  ) : (
                    <button key={`${line.id}-${i}`} type="button" className={`rr-word${speaking ? " on" : ""}`} onClick={() => select(line, i)}>
                      {word.text}
                    </button>
                  );
                }),
              )}
            </p>
          ))}
        </div>
      </section>

      <section className="rr-styles" aria-label="Caption style">
        <p className="studio-label">Style</p>
        <div className="rr-style-list">
          {(Object.keys(STYLES) as StyleId[]).map((id) => (
            <button
              key={id}
              className={`rr-style rr-style-${id}${look.style === id ? " on" : ""}`}
              aria-pressed={look.style === id}
              onClick={() => commit({ lines, look: { ...look, style: id } })}
            >
              <span className="rr-style-sample">{id === "highlight" ? <>Aa <i>Bb</i></> : "Aa Bb"}</span>
              <small>{STYLES[id].label}</small>
            </button>
          ))}
        </div>
        <p className="studio-label">Size</p>
        <div className="rr-seg">
          {(["s", "m", "l"] as SizeId[]).map((id) => (
            <button key={id} className={look.size === id ? "on" : ""} aria-pressed={look.size === id} onClick={() => commit({ lines, look: { ...look, size: id } })}>
              {id.toUpperCase()}
            </button>
          ))}
        </div>
        <p className="studio-label">Position</p>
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
            onSeeked={(e) => setTime(e.currentTarget.currentTime)}
            onLoadedMetadata={(e) => setDuration(e.currentTarget.duration)}
          />
        </div>
      </section>

      <section className="rr-timeline" aria-label="Timeline">
        <div className="rr-controls">
          <button className="rr-btn" onClick={toggle}>{playing ? "Pause" : "Play"}</button>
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
                  onClick={(e) => { e.stopPropagation(); select(line, 0); }}
                >
                  {line.words.map((w) => w.text).join(" ")}
                </button>
              ))}
            </div>
            <i className="rr-playhead" style={{ left: time * zoom }} />
          </div>
        </div>
      </section>
    </div>
  );
}
