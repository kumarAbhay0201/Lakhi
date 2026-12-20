"use client";

import { useCallback, useEffect, useState } from "react";
import ReviewRoom, { type Project } from "../ReviewRoom";

const KEY = "sublimer.reviewroom.demo";

/** Local demo: the files come from `python worker/review.py prepare`, edits stay in this browser. */
export default function Demo() {
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/demo/captions.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((data: Project) => {
        const saved = localStorage.getItem(KEY);
        setProject(saved ? { ...data, ...JSON.parse(saved) } : data);
      })
      .catch(() => setError("No demo files. Run: python worker/review.py prepare <video> frontend/public/demo"));
  }, []);

  const save = useCallback((snapshot: object) => localStorage.setItem(KEY, JSON.stringify(snapshot)), []);

  if (!project) return <main className="admin-denied"><p>{error || "Loading…"}</p></main>;
  return <ReviewRoom project={project} videoUrl="/demo/base.mp4" onSave={save} onExport={async () => ({ ok: false, message: "Export is not connected in the demo." })} />;
}
