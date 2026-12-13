"use client";

import { formatDate, formatDuration } from "../../../lib/admin/format";
import type { Health, StorageInfo } from "../../../lib/admin/types";
import { useAdminData } from "../../../lib/admin/useAdminData";
import { Notice, PageHeader, Stat, StorageCard } from "../components";

export default function HealthPage() {
  const health = useAdminData<Health>("/health");
  const storage = useAdminData<StorageInfo>((manual) => (manual ? "/storage?refresh=true" : "/storage"));
  const h = health.data;
  return (
    <>
      <PageHeader title="Health & storage" />
      <h2 className="admin-h2">Storage</h2>
      <Notice error={storage.error} loading={storage.loading} empty={!storage.data} />
      {storage.data ? <StorageCard info={storage.data} /> : null}

      <h2 className="admin-h2">Queue</h2>
      <Notice error={health.error} loading={health.loading} empty={!h} />
      {h ? (
        <>
          <section className="admin-grid">
            <Stat title="Queued" value={h.queued} hint={h.oldest_queued_seconds != null ? `oldest waiting ${formatDuration(h.oldest_queued_seconds)}` : "queue is empty"} tone={h.oldest_queued_seconds != null && h.oldest_queued_seconds > 600 ? "warn" : undefined} />
            <Stat title="Processing" value={h.processing} />
            <Stat title="Stuck (no heartbeat)" value={h.stale_processing} tone={h.stale_processing ? "bad" : undefined} hint="a worker stopped responding" />
            <Stat title="Abandoned uploads" value={h.abandoned_uploads} tone={h.abandoned_uploads ? "warn" : undefined} hint="waiting for the cleanup run" />
            <Stat title="Failed, last 24 h" value={h.failed_last_24h} tone={h.failed_last_24h ? "warn" : undefined} />
            <Stat title="Videos waiting to delete" value={h.videos_pending_delete} tone={h.videos_pending_delete ? "warn" : undefined} hint="removed after the next cleanup" />
          </section>
          <p className="admin-muted">Checked {formatDate(h.checked_at)}.</p>
        </>
      ) : null}
    </>
  );
}
