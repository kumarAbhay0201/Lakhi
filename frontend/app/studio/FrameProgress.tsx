/** A 9:16 frame whose border fills up as the work advances. Fills its parent, which must be 9:16. */
/** One closed outline that begins and ends at the top-left corner, running clockwise. */
const OUTLINE = "M1.5 8.5A7 7 0 0 1 8.5 1.5H81.5A7 7 0 0 1 88.5 8.5V151.5A7 7 0 0 1 81.5 158.5H8.5A7 7 0 0 1 1.5 151.5Z";

export function FrameBorder({ percent }: { percent: number }) {
  const value = Math.max(0, Math.min(100, percent));
  return (
    <svg className="fp-svg" viewBox="0 0 90 160" preserveAspectRatio="none" aria-hidden="true">
      <path className="fp-track" d={OUTLINE} />
      <path className="fp-fill" d={OUTLINE} pathLength={100} strokeDasharray={`${value} 100`} style={{ opacity: value > 0 ? 1 : 0 }} />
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
