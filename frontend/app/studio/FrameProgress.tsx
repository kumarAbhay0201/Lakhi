/** A 9:16 frame whose border fills up as the work advances. Fills its parent, which must be 9:16. */
export function FrameBorder({ percent }: { percent: number }) {
  const value = Math.max(0, Math.min(100, percent));
  return (
    <svg className="fp-svg" viewBox="0 0 90 160" aria-hidden="true">
      <rect className="fp-track" x="1.5" y="1.5" width="87" height="157" rx="7" pathLength={100} />
      <rect className="fp-fill" x="1.5" y="1.5" width="87" height="157" rx="7" pathLength={100}
        strokeDasharray="100" strokeDashoffset={100 - value} />
    </svg>
  );
}

/** The large version: the frame, the percentage in it, and what is happening underneath. */
export default function FramedProgress({ percent, label, hint }: { percent: number; label: string; hint?: string }) {
  const value = Math.round(Math.max(0, Math.min(100, percent)));
  return (
    <div className="fp" role="progressbar" aria-label="Making your video" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value} aria-valuetext={`${value}% ${label}`}>
      <div className="fp-frame">
        <FrameBorder percent={value} />
        <div className="fp-inner">
          <strong className="fp-percent st-mono">{value}<small>%</small></strong>
          <span className="fp-label">{label}</span>
        </div>
      </div>
      {hint ? <p className="fp-hint">{hint}</p> : null}
    </div>
  );
}
