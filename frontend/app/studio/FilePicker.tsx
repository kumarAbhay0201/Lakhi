"use client";

import { useRef, useState } from "react";
import { formatClock, formatSize, uploadName, type RuleResult } from "../../lib/studio/rules";

export type Picked = { id: string; file: File; durationSeconds: number | null | undefined };

export default function FilePicker({
  files, result, maxClips, disabled, onAdd, onMove, onRemove,
}: {
  files: Picked[];
  result: RuleResult;
  maxClips: number;
  disabled: boolean;
  onAdd: (list: File[]) => void;
  onMove: (index: number, delta: -1 | 1) => void;
  onRemove: (index: number) => void;
}) {
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  return (
    <div>
      <label
        className={`studio-drop${dragging ? " studio-drop-over" : ""}${disabled ? " studio-drop-disabled" : ""}`}
        onDragOver={(e) => { e.preventDefault(); if (!disabled) setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (!disabled) onAdd(Array.from(e.dataTransfer.files));
        }}
      >
        <input
          ref={input}
          type="file"
          multiple
          accept="video/*,.mkv,.avi"
          disabled={disabled}
          onChange={(e) => {
            onAdd(Array.from(e.target.files ?? []));
            e.target.value = "";
          }}
        />
        <strong>Drop your clips here</strong>
        <span>or tap to choose. Up to {maxClips} clips, 3 minutes in total.</span>
      </label>

      {files.length > 0 ? (
        <ol className="studio-files">
          {files.map((f, i) => {
            const problem = result.perClip[i];
            return (
              <li key={f.id} className={problem ? "studio-file-bad" : ""}>
                <span className="studio-file-num">{i + 1}</span>
                <div className="studio-file-main">
                  <b title={f.file.name}>{f.file.name}</b>
                  <small>
                    {formatSize(f.file.size)} · {f.durationSeconds === undefined ? "reading length…" : f.durationSeconds === null ? "length unknown" : formatClock(f.durationSeconds)}
                    {" "}· sent as {uploadName(i, f.file.name)}
                  </small>
                  {problem ? <small className="studio-error" role="alert">{problem}</small> : null}
                </div>
                {!disabled ? (
                  <div className="studio-file-actions">
                    <button type="button" aria-label={`Move clip ${i + 1} up`} disabled={i === 0} onClick={() => onMove(i, -1)}>↑</button>
                    <button type="button" aria-label={`Move clip ${i + 1} down`} disabled={i === files.length - 1} onClick={() => onMove(i, 1)}>↓</button>
                    <button type="button" aria-label={`Remove clip ${i + 1}`} onClick={() => onRemove(i)}>✕</button>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>
      ) : null}
    </div>
  );
}
