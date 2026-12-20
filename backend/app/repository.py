"""Parameterized SQL for the Neon schema (backend/migrations).

Every function takes an open connection so callers control the transaction.
All values are passed as query parameters; never build SQL with string
formatting.
"""

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

Row = dict[str, Any]


def upsert_app_user(
    conn: psycopg.Connection,
    *,
    user_id: UUID,
    email: str,
    display_name: str | None,
) -> Row:
    """Create the profile for an authenticated user, or refresh its email/name."""
    row = conn.execute(
        """
        INSERT INTO app_users (id, email, display_name, access_status)
        VALUES (
            %(id)s, %(email)s, %(name)s,
            -- Only a pre-approved email on a verified Google account starts active.
            CASE WHEN EXISTS (SELECT 1 FROM waiting_list w
                              WHERE lower(w.email) = %(email)s AND w.approved_at IS NOT NULL)
                  AND EXISTS (SELECT 1 FROM neon_auth."user" nu
                              WHERE nu.id = %(id)s AND nu."emailVerified" = true)
                  AND EXISTS (SELECT 1 FROM neon_auth.account a
                              WHERE a."userId" = %(id)s AND a."providerId" = 'google')
                 THEN 'active' ELSE 'waitlist' END
        )
        ON CONFLICT (id) DO UPDATE
            SET email = EXCLUDED.email,
                display_name = COALESCE(EXCLUDED.display_name, app_users.display_name)
        RETURNING *
        """,
        {"id": user_id, "email": email.strip().lower(), "name": display_name},
    ).fetchone()
    assert row is not None
    return row


def get_google_account_id(conn: psycopg.Connection, user_id: UUID) -> str | None:
    """The user's Google subject from Neon Auth, or None if they did not sign in with Google."""
    row = conn.execute(
        'SELECT "accountId" FROM neon_auth.account WHERE "userId" = %s AND "providerId" = %s',
        (user_id, "google"),
    ).fetchone()
    return row["accountId"] if row else None


def add_to_waiting_list(
    conn: psycopg.Connection,
    *,
    user_id: UUID | None,
    email: str,
    name: str | None,
    provider: str,
    provider_subject: str | None,
) -> tuple[Row, bool]:
    """Idempotently register an email. Returns (row, created)."""
    email = email.strip().lower()
    inserted = conn.execute(
        """
        INSERT INTO waiting_list (user_id, email, name, provider, provider_subject)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT DO NOTHING
        RETURNING *
        """,
        (user_id, email, name, provider, provider_subject),
    ).fetchone()
    if inserted is not None:
        return inserted, True

    # A unique index fired: find the existing entry by email, then by identity.
    existing = conn.execute(
        "SELECT * FROM waiting_list WHERE lower(email) = %s",
        (email,),
    ).fetchone()
    if existing is None and provider_subject is not None:
        existing = conn.execute(
            "SELECT * FROM waiting_list WHERE provider = %s AND provider_subject = %s",
            (provider, provider_subject),
        ).fetchone()
    if existing is None:
        raise RuntimeError("Waiting-list insert conflicted but no existing row was found.")
    return existing, False


# --------------------------------------------------------------------------- jobs

OPEN_STATUSES = ("awaiting_upload", "queued", "processing")


def lock_user(conn: psycopg.Connection, user_id: UUID) -> Row:
    """Serialise per-user decisions (quota, retention) by locking the profile row."""
    row = conn.execute("SELECT * FROM app_users WHERE id = %s FOR UPDATE", (user_id,)).fetchone()
    if row is None:
        raise LookupError("user profile not found")
    return row


def count_open_jobs(conn: psycopg.Connection, user_id: UUID, *, window_seconds: int) -> int:
    """Jobs that are still using resources. Expired, never-started uploads do not count."""
    row = conn.execute(
        """
        SELECT count(*) AS n FROM edit_jobs
        WHERE user_id = %s AND (
            status IN ('queued', 'processing')
            OR (status = 'awaiting_upload'
                AND created_at > now() - make_interval(secs => %s))
        )
        """,
        (user_id, window_seconds),
    ).fetchone()
    assert row is not None
    return row["n"]


def count_recent_jobs(conn: psycopg.Connection, user_id: UUID, *, seconds: int) -> int:
    """New videos started recently. Exports have their own limit, so they are not counted here."""
    row = conn.execute(
        """
        SELECT count(*) AS n FROM edit_jobs
        WHERE user_id = %s AND feature_code <> 'render'
          AND created_at > now() - make_interval(secs => %s)
        """,
        (user_id, seconds),
    ).fetchone()
    assert row is not None
    return row["n"]


# One definition of "this job uses quota", shared by the job API and the admin panel
# so the two can never disagree. Alias the edit_jobs table as `j`.
QUOTA_COUNTS_SQL = """(
    (j.status = 'succeeded' AND j.finished_at >= %(period_start)s)
    OR j.status IN ('queued', 'processing')
    OR (j.status = 'awaiting_upload'
        AND j.created_at > now() - make_interval(secs => %(window)s))
)"""

# A job that still holds resources (same rule as count_open_jobs).
OPEN_JOB_SQL = """(
    j.status IN ('queued', 'processing')
    OR (j.status = 'awaiting_upload'
        AND j.created_at > now() - make_interval(secs => %(window)s))
)"""


def count_quota_used(
    conn: psycopg.Connection,
    user_id: UUID,
    feature_code: str,
    *,
    period_start: Any,
    window_seconds: int,
) -> int:
    """Successful jobs this period plus jobs in flight (reserved so parallel requests cannot overshoot)."""
    row = conn.execute(
        f"""
        SELECT count(*) AS n FROM edit_jobs j
        WHERE j.user_id = %(user_id)s AND j.feature_code = %(feature)s AND {QUOTA_COUNTS_SQL}
        """,
        {
            "user_id": user_id,
            "feature": feature_code,
            "period_start": period_start,
            "window": window_seconds,
        },
    ).fetchone()
    assert row is not None
    return row["n"]


def insert_job(
    conn: psycopg.Connection,
    *,
    job_id: UUID,
    user_id: UUID,
    feature_code: str,
    options: dict[str, Any],
) -> Row:

    row = conn.execute(
        """
        INSERT INTO edit_jobs (id, user_id, feature_code, status, options)
        VALUES (%s, %s, %s, 'awaiting_upload', %s)
        RETURNING *
        """,
        (job_id, user_id, feature_code, Jsonb(options)),
    ).fetchone()
    assert row is not None
    return row


def get_job(conn: psycopg.Connection, job_id: UUID, user_id: UUID) -> Row | None:
    """Ownership is part of the query: another user's job looks like a missing one."""
    return conn.execute(
        "SELECT * FROM edit_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()


def register_inputs_and_queue(
    conn: psycopg.Connection,
    *,
    job_id: UUID,
    user_id: UUID,
    inputs: list[dict[str, Any]],
    window_seconds: int,
) -> bool:
    """Record verified uploads and move the job to `queued`. False if it is no longer eligible."""
    updated = conn.execute(
        """
        UPDATE edit_jobs SET status = 'queued'
        WHERE id = %s AND user_id = %s AND status = 'awaiting_upload'
          AND created_at > now() - make_interval(secs => %s)
        """,
        (job_id, user_id, window_seconds),
    )
    if updated.rowcount != 1:
        return False
    for item in inputs:
        conn.execute(
            """
            INSERT INTO edit_job_inputs
                (edit_job_id, user_id, input_type, clip_number, bucket_name, object_key,
                 filename, content_type, size_bytes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                job_id,
                user_id,
                item["input_type"],
                item["clip_number"],
                item["bucket_name"],
                item["object_key"],
                item["filename"],
                item["content_type"],
                item["size_bytes"],
            ),
        )
    return True


def cancel_job(conn: psycopg.Connection, job_id: UUID, user_id: UUID) -> Row | None:
    """Cancel an open job. Returns the row, or None if it was not open."""
    return conn.execute(
        """
        UPDATE edit_jobs
        SET status = 'cancelled', error_code = 'cancelled_by_user', finished_at = now()
        WHERE id = %s AND user_id = %s AND status IN ('awaiting_upload', 'queued', 'processing')
        RETURNING *
        """,
        (job_id, user_id),
    ).fetchone()


# ---------------------------------------------------------------- worker primitives


def claim_next_job(conn: psycopg.Connection, worker_id: str) -> Row | None:
    """Atomically take the oldest queued job. Safe with several workers."""
    return conn.execute(
        """
        UPDATE edit_jobs
        SET status = 'processing', stage = 'validating', worker_id = %s,
            heartbeat_at = now(), started_at = COALESCE(started_at, now()),
            attempt_count = attempt_count + 1, progress = 0
        WHERE id = (
            SELECT id FROM edit_jobs WHERE status = 'queued'
            ORDER BY created_at
            FOR UPDATE SKIP LOCKED
            LIMIT 1
        )
        RETURNING *
        """,
        (worker_id,),
    ).fetchone()


def heartbeat(
    conn: psycopg.Connection,
    job_id: UUID,
    worker_id: str,
    stage: str | None = None,
    progress: int | None = None,
) -> bool:
    """Prove liveness (and report progress, 0 to 100). False means the job was cancelled or reassigned: stop."""
    result = conn.execute(
        """
        UPDATE edit_jobs
        SET heartbeat_at = now(), stage = COALESCE(%s, stage),
            progress = COALESCE(%s, progress)
        WHERE id = %s AND worker_id = %s AND status = 'processing'
        """,
        (stage, progress, job_id, worker_id),
    )
    return result.rowcount == 1


def fail_job(conn: psycopg.Connection, job_id: UUID, worker_id: str, error_code: str) -> bool:
    result = conn.execute(
        """
        UPDATE edit_jobs SET status = 'failed', error_code = %s, finished_at = now()
        WHERE id = %s AND worker_id = %s AND status = 'processing'
        """,
        (error_code, job_id, worker_id),
    )
    return result.rowcount == 1


def requeue_or_fail_stale(
    conn: psycopg.Connection, *, stale_seconds: int, max_attempts: int
) -> list[Row]:
    """Jobs whose worker stopped heartbeating go back to the queue, or fail after max attempts."""
    return conn.execute(
        """
        UPDATE edit_jobs
        SET status = CASE WHEN attempt_count >= %(max)s THEN 'failed' ELSE 'queued' END,
            error_code = CASE WHEN attempt_count >= %(max)s THEN 'worker_timeout' END,
            finished_at = CASE WHEN attempt_count >= %(max)s THEN now() END,
            worker_id = NULL, heartbeat_at = NULL, stage = NULL
        WHERE status = 'processing'
          AND heartbeat_at < now() - make_interval(secs => %(stale)s)
        RETURNING id, user_id, status
        """,
        {"max": max_attempts, "stale": stale_seconds},
    ).fetchall()


def list_expired_uploads(
    conn: psycopg.Connection, *, window_seconds: int, limit: int
) -> list[Row]:
    return conn.execute(
        """
        SELECT id, user_id FROM edit_jobs
        WHERE status = 'awaiting_upload'
          AND created_at <= now() - make_interval(secs => %s)
        ORDER BY created_at LIMIT %s
        """,
        (window_seconds, limit),
    ).fetchall()


def expire_upload(conn: psycopg.Connection, job_id: UUID) -> bool:
    result = conn.execute(
        """
        UPDATE edit_jobs SET status = 'cancelled', error_code = 'upload_expired', finished_at = now()
        WHERE id = %s AND status = 'awaiting_upload'
        """,
        (job_id,),
    )
    return result.rowcount == 1


def job_ids_in_status(conn: psycopg.Connection, job_ids: list[UUID], statuses: tuple[str, ...]) -> set[UUID]:
    if not job_ids:
        return set()
    rows = conn.execute(
        "SELECT id FROM edit_jobs WHERE id = ANY(%s) AND status = ANY(%s)",
        (job_ids, list(statuses)),
    ).fetchall()
    return {row["id"] for row in rows}


# --------------------------------------------------------------- finished videos


def finalize_job(
    conn: psycopg.Connection,
    *,
    job_id: UUID,
    user_id: UUID,
    video_id: UUID,
    bucket_name: str,
    object_key: str,
    filename: str,
    size_bytes: int,
    duration_ms: int,
    width: int,
    height: int,
    keep: int = 5,
) -> list[Row]:
    """Mark the job succeeded, save the video and demote all but the newest `keep`.

    Runs under the per-user row lock so two finishing jobs cannot both decide
    there is room. Returns the videos now `deleting`: the caller deletes their
    objects, then calls `delete_video_row` for each one that storage confirmed.
    """
    lock_user(conn, user_id)
    done = conn.execute(
        """
        UPDATE edit_jobs SET status = 'succeeded', stage = NULL, progress = 100, finished_at = now()
        WHERE id = %s AND user_id = %s AND status = 'processing'
        """,
        (job_id, user_id),
    )
    if done.rowcount != 1:
        raise LookupError("job is not processing")
    conn.execute(
        """
        INSERT INTO videos (id, user_id, edit_job_id, bucket_name, object_key, filename,
                            content_type, size_bytes, duration_ms, width, height)
        VALUES (%s, %s, %s, %s, %s, %s, 'video/mp4', %s, %s, %s, %s)
        """,
        (video_id, user_id, job_id, bucket_name, object_key, filename, size_bytes,
         duration_ms, width, height),
    )
    return conn.execute(
        """
        UPDATE videos SET status = 'deleting'
        WHERE id IN (
            SELECT id FROM videos WHERE user_id = %s AND status = 'ready'
            ORDER BY created_at DESC, id DESC
            OFFSET %s
        )
        RETURNING id, bucket_name, object_key
        """,
        (user_id, keep),
    ).fetchall()


def finalize_prepare(
    conn: psycopg.Connection,
    *,
    job_id: UUID,
    user_id: UUID,
    video_id: UUID,
    bucket_name: str,
    base_object_key: str,
    base_size_bytes: int,
    filename: str,
    title: str,
    duration_ms: int,
    lines: list[dict[str, Any]],
    look: dict[str, str],
    keep: int = 5,
) -> list[Row]:
    """Like `finalize_job`, for the review room: the video is the clean file plus its captions.

    There is no finished file yet (that comes from Export), so the output columns stay empty.
    """
    lock_user(conn, user_id)
    done = conn.execute(
        """
        UPDATE edit_jobs SET status = 'succeeded', stage = NULL, progress = 100, finished_at = now()
        WHERE id = %s AND user_id = %s AND status = 'processing'
        """,
        (job_id, user_id),
    )
    if done.rowcount != 1:
        raise LookupError("job is not processing")
    conn.execute(
        """
        INSERT INTO videos (id, user_id, edit_job_id, bucket_name, base_object_key, base_size_bytes,
                            filename, title, duration_ms, width, height)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1080, 1920)
        """,
        (video_id, user_id, job_id, bucket_name, base_object_key, base_size_bytes, filename, title,
         duration_ms),
    )
    conn.execute(
        "INSERT INTO video_captions (video_id, user_id, words, style) VALUES (%s, %s, %s, %s)",
        (video_id, user_id, Jsonb(lines), Jsonb(look)),
    )
    return conn.execute(
        """
        UPDATE videos SET status = 'deleting'
        WHERE id IN (
            SELECT id FROM videos WHERE user_id = %s AND status = 'ready'
            ORDER BY created_at DESC, id DESC
            OFFSET %s
        )
        RETURNING id, bucket_name, object_key, base_object_key
        """,
        (user_id, keep),
    ).fetchall()


RENDER = "render"


def render_counts(conn: psycopg.Connection, user_id: UUID, video_id: UUID) -> Row:
    """Export counts used for limits: open for this video, open for the user, last hour, all for this video."""
    row = conn.execute(
        """
        SELECT
          count(*) FILTER (WHERE status IN ('queued', 'processing')
                           AND options ->> 'video_id' = %(video)s) AS open_for_video,
          count(*) FILTER (WHERE status IN ('queued', 'processing')) AS open_for_user,
          count(*) FILTER (WHERE created_at > now() - interval '1 hour') AS last_hour,
          count(*) FILTER (WHERE options ->> 'video_id' = %(video)s) AS for_video
        FROM edit_jobs WHERE user_id = %(user)s AND feature_code = 'render'
        """,
        {"user": user_id, "video": str(video_id)},
    ).fetchone()
    assert row is not None
    return row


def open_render_for_video(conn: psycopg.Connection, user_id: UUID, video_id: UUID) -> Row | None:
    return conn.execute(
        """
        SELECT * FROM edit_jobs
        WHERE user_id = %s AND feature_code = 'render' AND status IN ('queued', 'processing')
          AND options ->> 'video_id' = %s
        ORDER BY created_at DESC LIMIT 1
        """,
        (user_id, str(video_id)),
    ).fetchone()


def insert_render_job(conn: psycopg.Connection, *, user_id: UUID, video_id: UUID, revision: int) -> Row:
    """An export job goes straight to the queue: it has no files to upload."""
    row = conn.execute(
        """
        INSERT INTO edit_jobs (user_id, feature_code, status, options)
        VALUES (%s, 'render', 'queued', %s)
        RETURNING *
        """,
        (user_id, Jsonb({"video_id": str(video_id), "revision": revision})),
    ).fetchone()
    assert row is not None
    return row


def get_render_source(conn: psycopg.Connection, job: Row) -> Row | None:
    """What the worker needs to burn the captions in: the clean video, the words and the look."""
    return conn.execute(
        """
        SELECT v.id, v.bucket_name, v.base_object_key, c.words, c.style, c.revision
        FROM videos v JOIN video_captions c ON c.video_id = v.id
        WHERE v.id = %s AND v.user_id = %s AND v.status = 'ready'
        """,
        (job["options"]["video_id"], job["user_id"]),
    ).fetchone()


def finalize_render(
    conn: psycopg.Connection,
    *,
    job_id: UUID,
    user_id: UUID,
    video_id: UUID,
    object_key: str,
    size_bytes: int,
    revision: int,
) -> None:
    """Mark the export done and attach the finished file. Rolls back if the video was deleted meanwhile."""
    lock_user(conn, user_id)
    done = conn.execute(
        """
        UPDATE edit_jobs SET status = 'succeeded', stage = NULL, progress = 100, finished_at = now()
        WHERE id = %s AND user_id = %s AND status = 'processing'
        """,
        (job_id, user_id),
    )
    if done.rowcount != 1:
        raise LookupError("job is not processing")
    updated = conn.execute(
        """
        UPDATE videos SET object_key = %s, content_type = 'video/mp4', size_bytes = %s
        WHERE id = %s AND user_id = %s AND status = 'ready'
        """,
        (object_key, size_bytes, video_id, user_id),
    )
    if updated.rowcount != 1:
        raise LookupError("video is gone")
    conn.execute(
        "UPDATE video_captions SET exported_revision = %s WHERE video_id = %s", (revision, video_id)
    )


def get_captions(conn: psycopg.Connection, video_id: UUID, user_id: UUID) -> Row | None:
    """The captions with their video. Ownership is part of the query."""
    return conn.execute(
        """
        SELECT v.id, v.filename, v.title, v.duration_ms, v.base_object_key,
               c.words, c.style, c.revision, c.exported_revision
        FROM videos v JOIN video_captions c ON c.video_id = v.id
        WHERE v.id = %s AND v.user_id = %s AND v.status = 'ready'
        """,
        (video_id, user_id),
    ).fetchone()


def save_captions(
    conn: psycopg.Connection,
    *,
    video_id: UUID,
    user_id: UUID,
    lines: list[dict[str, Any]],
    look: dict[str, str],
    revision: int,
) -> int | None:
    """Save when `revision` is the stored one, so two tabs cannot overwrite each other.

    Returns the new revision, or None when nothing matched (stale revision or not yours).
    """
    row = conn.execute(
        """
        UPDATE video_captions c
        SET words = %s, style = %s, revision = c.revision + 1, updated_at = now()
        FROM videos v
        WHERE c.video_id = %s AND c.user_id = %s AND c.revision = %s
          AND v.id = c.video_id AND v.status = 'ready'
        RETURNING c.revision
        """,
        (Jsonb(lines), Jsonb(look), video_id, user_id, revision),
    ).fetchone()
    return row["revision"] if row else None


def list_deleting_videos(conn: psycopg.Connection, *, limit: int) -> list[Row]:
    return conn.execute(
        "SELECT id, bucket_name, object_key, base_object_key FROM videos WHERE status = 'deleting' "
        "ORDER BY created_at LIMIT %s",
        (limit,),
    ).fetchall()


def delete_video_row(conn: psycopg.Connection, video_id: UUID) -> None:
    """Only after storage confirmed the object is gone."""
    conn.execute("DELETE FROM videos WHERE id = %s AND status = 'deleting'", (video_id,))


def list_ready_videos(conn: psycopg.Connection, user_id: UUID, *, limit: int = 5) -> list[Row]:
    return conn.execute(
        """
        SELECT id, filename, title, size_bytes, duration_ms, width, height, created_at
        FROM videos WHERE user_id = %s AND status = 'ready'
        ORDER BY created_at DESC, id DESC LIMIT %s
        """,
        (user_id, limit),
    ).fetchall()


def get_ready_video(conn: psycopg.Connection, video_id: UUID, user_id: UUID) -> Row | None:
    return conn.execute(
        "SELECT * FROM videos WHERE id = %s AND user_id = %s AND status = 'ready'",
        (video_id, user_id),
    ).fetchone()


def get_video_for_job(conn: psycopg.Connection, job_id: UUID, user_id: UUID) -> Row | None:
    return conn.execute(
        "SELECT id FROM videos WHERE edit_job_id = %s AND user_id = %s AND status = 'ready'",
        (job_id, user_id),
    ).fetchone()


# ---------------------------------------------------------------- admin and access


def get_admin_role(conn: psycopg.Connection, user_id: UUID) -> str | None:
    """The user's active admin role, or None. Read on every admin request (never from the token)."""
    row = conn.execute(
        "SELECT role FROM app_admins WHERE user_id = %s AND revoked_at IS NULL", (user_id,)
    ).fetchone()
    return row["role"] if row else None


def get_access_status(conn: psycopg.Connection, user_id: UUID) -> str | None:
    row = conn.execute("SELECT access_status FROM app_users WHERE id = %s", (user_id,)).fetchone()
    return row["access_status"] if row else None


def log_admin_action(
    conn: psycopg.Connection,
    *,
    admin_id: UUID,
    action: str,
    target_user_id: UUID | None = None,
    details: dict | None = None,
) -> None:
    """Record an admin action. Call inside the same transaction as the action itself."""
    conn.execute(
        """
        INSERT INTO admin_audit_log (admin_id, action, target_user_id, details)
        VALUES (%s, %s, %s, %s)
        """,
        (admin_id, action, target_user_id, Jsonb(details or {})),
    )


def list_jobs_for_user(conn: psycopg.Connection, user_id: UUID, *, limit: int) -> list[Row]:
    """The user's newest jobs. Never returns `options` (it holds storage keys)."""
    return conn.execute(
        """
        SELECT j.id, j.feature_code, j.status, j.stage, j.error_code,
               j.created_at, j.finished_at, v.id AS video_id
        FROM edit_jobs j
        LEFT JOIN videos v ON v.edit_job_id = j.id AND v.status = 'ready'
        WHERE j.user_id = %s
        ORDER BY j.created_at DESC, j.id LIMIT %s
        """,
        (user_id, limit),
    ).fetchall()


def get_profile(conn: psycopg.Connection, user_id: UUID) -> Row | None:
    return conn.execute(
        "SELECT access_status, plan_code FROM app_users WHERE id = %s", (user_id,)
    ).fetchone()


def count_ready_videos(conn: psycopg.Connection, user_id: UUID) -> int:
    row = conn.execute(
        "SELECT count(*) AS n FROM videos WHERE user_id = %s AND status = 'ready'", (user_id,)
    ).fetchone()
    assert row is not None
    return row["n"]
