"""Housekeeping that keeps storage and the queue from silently growing.

Run `python -m app.maintenance` on a schedule (every few minutes). Each step is
idempotent and safe to run concurrently with the API and the worker. Storage
deletes happen *before* the database row is changed, so a failed delete is
simply retried on the next run.
"""

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from . import repository, storage
from .config import get_settings
from .db import close_pool, connection

log = logging.getLogger("lakhi.maintenance")

BATCH = 100


def expire_abandoned_uploads() -> int:
    """Jobs whose upload window passed without a start: delete their files, then cancel."""
    settings = get_settings()
    with connection() as conn:
        expired = repository.list_expired_uploads(
            conn, window_seconds=settings.job_upload_window_seconds, limit=BATCH
        )
    done = 0
    for job in expired:
        try:
            storage.delete_prefix(storage.staging_prefix(job["user_id"], job["id"]))
        except storage.StorageError:
            log.warning("could not clear staging for job %s; will retry", job["id"])
            continue
        with connection() as conn:
            done += int(repository.expire_upload(conn, job["id"]))
    return done


def reap_stale_jobs() -> int:
    """Re-queue jobs whose worker went silent; fail them after the last attempt."""
    settings = get_settings()
    with connection() as conn:
        reaped = repository.requeue_or_fail_stale(
            conn,
            stale_seconds=settings.job_stale_heartbeat_seconds,
            max_attempts=settings.job_max_attempts,
        )
    for job in reaped:
        if job["status"] == "failed":
            try:
                storage.delete_prefix(storage.staging_prefix(job["user_id"], job["id"]))
            except storage.StorageError:
                log.warning("could not clear staging for failed job %s", job["id"])
    return len(reaped)


def delete_demoted_videos() -> int:
    """Finish deleting videos beyond the newest five; drop the row only once storage confirms."""
    with connection() as conn:
        pending = repository.list_deleting_videos(conn, limit=BATCH)
    removed = 0
    for video in pending:
        try:
            for key in (video["object_key"], video["base_object_key"]):
                if key:
                    storage.delete_object(key)
        except storage.StorageError:
            log.warning("could not delete video object %s; will retry", video["id"])
            continue
        with connection() as conn:
            repository.delete_video_row(conn, video["id"])
        removed += 1
    return removed


def sweep_orphaned_staging() -> int:
    """Delete staging objects that belong to no live job (finished, cancelled, or unknown)."""
    settings = get_settings()
    grace = timedelta(seconds=settings.job_upload_window_seconds * 2)
    cutoff = datetime.now(UTC) - grace
    objects = [o for o in storage.list_objects("staging/", limit=2000) if o["last_modified"] < cutoff]

    by_job: dict[UUID, list[str]] = {}
    for obj in objects:
        parts = obj["key"].split("/")  # staging/<user>/<job>/<file>
        try:
            by_job.setdefault(UUID(parts[2]), []).append(obj["key"])
        except (IndexError, ValueError):
            by_job.setdefault(UUID(int=0), []).append(obj["key"])  # malformed key: orphan

    with connection() as conn:
        live = repository.job_ids_in_status(conn, list(by_job), repository.OPEN_STATUSES)
    removed = 0
    for job_id, keys in by_job.items():
        if job_id in live:
            continue
        for key in keys:
            storage.delete_object(key)
            removed += 1
    return removed


def run_all() -> dict[str, int]:
    results: dict[str, int] = {}
    for name, step in (
        ("expired_uploads", expire_abandoned_uploads),
        ("reaped_jobs", reap_stale_jobs),
        ("deleted_videos", delete_demoted_videos),
        ("orphans_removed", sweep_orphaned_staging),
    ):
        try:
            results[name] = step()
        except Exception:  # one failing step must not block the others
            log.exception("maintenance step %s failed", name)
            results[name] = -1
    return results


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        log.info("maintenance: %s", run_all())
    finally:
        close_pool()
