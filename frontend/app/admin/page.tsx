"use client";

import Link from "next/link";
import { percent } from "../../lib/admin/format";
import type { Overview, StorageInfo } from "../../lib/admin/types";
import { useAdminData } from "../../lib/admin/useAdminData";
import { Notice, PageHeader, Stat, StorageCard } from "./components";

function JobsChart({ days }: { days: Overview["jobs_per_day"] }) {
  const max = Math.max(1, ...days.map((d) => d.created));
  return (
    <div className="admin-chart" role="img" aria-label="Jobs created per day, last 14 days">
      {days.map((d) => (
        <div key={d.day} className="admin-chart-col" title={`${d.day}: ${d.created} created, ${d.succeeded} succeeded, ${d.failed} failed`}>
          <div className="admin-chart-bar" style={{ height: `${(d.created / max) * 100}%` }}>
            <i className="admin-chart-ok" style={{ height: d.created ? `${(d.succeeded / d.created) * 100}%` : 0 }} />
            <i className="admin-chart-bad" style={{ height: d.created ? `${(d.failed / d.created) * 100}%` : 0 }} />
          </div>
          <span>{d.day.slice(8)}</span>
        </div>
      ))}
    </div>
  );
}

export default function OverviewPage() {
  const overview = useAdminData<Overview>("/overview");
  const storage = useAdminData<StorageInfo>((manual) => (manual ? "/storage?refresh=true" : "/storage"));
  const o = overview.data;

  return (
    <>
      <PageHeader title="Overview" />
      <Notice error={overview.error} loading={overview.loading} empty={!o} />
      {o ? (
        <>
          <section className="admin-grid">
            <Stat title="Users" value={o.users.total} hint={`${o.users.active} active · ${o.users.waitlist} waiting · ${o.users.suspended} suspended`} />
            <Stat title="Jobs this month" value={o.jobs.this_month} hint={`${o.jobs.today} today · ${o.jobs.open} open`} />
            <Stat
              title="Success rate (month)"
              value={percent(o.jobs.success_rate)}
              hint={`${o.jobs.succeeded} ok · ${o.jobs.failed} failed · ${o.jobs.cancelled} cancelled`}
              tone={o.jobs.success_rate != null && o.jobs.success_rate < 0.8 ? "warn" : undefined}
            />
            <Stat title="Saved videos" value={o.videos.ready} hint="latest 5 per user are kept" />
          </section>

          <section className="admin-split">
            <div className="admin-card">
              <h2>Jobs, last 14 days</h2>
              <JobsChart days={o.jobs_per_day} />
              <p className="admin-legend"><i className="admin-chart-ok" /> succeeded <i className="admin-chart-bad" /> failed <i className="admin-chart-other" /> other</p>
            </div>
            <div className="admin-stack">
              {storage.data ? <StorageCard info={storage.data} compact /> : <Notice error={storage.error} loading={storage.loading} empty />}
              <div className="admin-card">
                <h2>Waiting list</h2>
                <p className="admin-big">{o.users.waitlist} <small>people waiting for approval</small></p>
                <p className="admin-muted">{o.waiting_list.approved} of {o.waiting_list.total} list entries approved.</p>
                <Link className="admin-link" href="/admin/waiting-list">Review the waiting list →</Link>
              </div>
            </div>
          </section>

          <section className="admin-card">
            <h2>Plans</h2>
            <div className="admin-plans">
              {(["free", "pro", "editors_pro"] as const).map((p) => (
                <div key={p}>
                  <b>{p.replace("_", " ")}</b>
                  <span>{o.users[p]} users</span>
                  <span>{o.quota_limits[p]} auto-captions / month</span>
                </div>
              ))}
            </div>
          </section>
        </>
      ) : null}
    </>
  );
}
