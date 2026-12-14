"use client";

import { useEffect, useState } from "react";
import { downloadLink, friendlyError, listVideos, type VideoItem } from "../../lib/studio/api";
import { formatClock, formatSize } from "../../lib/studio/rules";

export default function MyVideos({ refreshKey }: { refreshKey: number }) {
  const [videos, setVideos] = useState<VideoItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    listVideos()
      .then((r) => !cancelled && setVideos(r.videos))
      .catch((e) => !cancelled && setError(friendlyError(e)));
    return () => { cancelled = true; };
  }, [refreshKey]);

  async function download(id: string) {
    try {
      // The link lives 5 minutes, so it is fetched on click and never stored.
      const { url } = await downloadLink(id);
      window.location.assign(url);
    } catch (e) {
      setError(friendlyError(e));
    }
  }

  return (
    <section className="studio-card" aria-labelledby="my-videos">
      <h2 id="my-videos">Your videos</h2>
      <p className="studio-hint">We keep your latest 5. Older ones are removed when you make new ones.</p>
      {error ? <p className="studio-error" role="alert">{error}</p> : null}
      {videos === null && !error ? <p className="studio-hint">Loading…</p> : null}
      {videos && videos.length === 0 ? <p className="studio-hint">Nothing yet. Your finished videos will appear here.</p> : null}
      {videos && videos.length > 0 ? (
        <ul className="studio-videos">
          {videos.map((v) => (
            <li key={v.id}>
              <div>
                <b>{new Date(v.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</b>
                <small>
                  {v.duration_ms ? formatClock(v.duration_ms / 1000) : "—"} · {formatSize(v.size_bytes)}
                  {v.width && v.height ? ` · ${v.width}×${v.height}` : ""}
                </small>
              </div>
              <button className="studio-button" onClick={() => download(v.id)}>Download</button>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
