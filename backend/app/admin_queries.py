"""Read and write SQL for the admin panel.

Rules that keep this safe:
* every value is a query parameter; the only text spliced into SQL is a fixed
  fragment chosen from an allow-list in this file (sort order, filters);
* every list is paginated and capped at MAX_PAGE_SIZE;
* SELECT lists are explicit. Nothing returns `edit_jobs.options` or object keys
  (they contain storage paths), signed URLs, tokens or file contents.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

import psycopg

from . import plans
from .repository import OPEN_JOB_SQL, QUOTA_COUNTS_SQL, Row

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 25

ACCESS_STATES = ("waitlist", "active", "suspended")
JOB_STATES = ("awaiting_upload", "queued", "processing", "succeeded", "failed", "cancelled")

USER_SORTS = {
    "joined": "u.created_at",
    "email": "lower(u.email)",
    "used": "COALESCE(q.used, 0)",
    "last_job": "q.last_job_at",
    "last_sign_in": "auth.last_sign_in",
}


def clamp_page(page: int, page_size: int) -> tuple[int, int, int]:
    """(page, page_size, offset) with hard bounds."""
    page = max(1, page)
    page_size = max(1, min(MAX_PAGE_SIZE, page_size))
    return page, page_size, (page - 1) * page_size


def like_pattern(text: str) -> str:
    """Escape LIKE wildcards so a search for `50%` matches the text, not everything."""
    escaped = text.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escaped}%"


# ----------------------------------------------------------------------------- users

_USER_COLUMNS = """
    u.id, u.email, u.display_name, u.plan_code, u.access_status, u.created_at,
    u.access_changed_at,
    nu."emailVerified" AS email_verified,
    COALESCE(nu.banned, false) AS banned,
    COALESCE(auth.providers, ARRAY[]::text[]) AS providers,
    auth.last_sign_in,
    COALESCE(q.used, 0) AS quota_used,
    COALESCE(q.open_jobs, 0) AS open_jobs,
    q.last_job_at,
    COALESCE(v.ready, 0) AS ready_videos
"""

_USER_JOINS = """
FROM app_users u
LEFT JOIN neon_auth."user" nu ON nu.id = u.id
LEFT JOIN LATERAL (
    SELECT array_agg(DISTINCT a."providerId") AS providers,
           (SELECT max(s."createdAt") FROM neon_auth.session s WHERE s."userId" = u.id)
               AS last_sign_in
    FROM neon_auth.account a WHERE a."userId" = u.id
) auth ON true
LEFT JOIN LATERAL (
    SELECT count(*) FILTER (WHERE {quota}) AS used,
           count(*) FILTER (WHERE {open}) AS open_jobs,
           max(j.created_at) AS last_job_at
    FROM edit_jobs j WHERE j.user_id = u.id AND j.feature_code = %(feature)s
) q ON true
LEFT JOIN LATERAL (
    SELECT count(*) AS ready FROM videos vv WHERE vv.user_id = u.id AND vv.status = 'ready'
) v ON true
""".format(quota=QUOTA_COUNTS_SQL, open=OPEN_JOB_SQL)


def _with_quota(row: Row, feature: str) -> Row:
    limit = plans.monthly_quota(row["plan_code"], feature)
    used = row.pop("quota_used")
    row["quota"] = {
        feature: {"used": used, "limit": limit, "remaining": max(0, limit - used)},
    }
    row["can_activate"] = (
        bool(row["email_verified"]) and "google" in row["providers"] and not row["banned"]
    )
    return row


def list_users(
    conn: psycopg.Connection,
    *,
    q: str | None,
    plan: str | None,
    access: str | None,
    sort: str,
    descending: bool,
    page: int,
    page_size: int,
    period_start: datetime,
    window_seconds: int,
    feature: str = plans.AUTO_CAPTION,
) -> tuple[list[Row], int]:
    page, page_size, offset = clamp_page(page, page_size)
    where, params = ["true"], {
        "feature": feature,
        "period_start": period_start,
        "window": window_seconds,
        "limit": page_size,
        "offset": offset,
    }
    if q and q.strip():
        where.append("(u.email ILIKE %(like)s ESCAPE '!' OR u.display_name ILIKE %(like)s ESCAPE '!')")
        params["like"] = like_pattern(q)
    if plan:
        where.append("u.plan_code = %(plan)s")
        params["plan"] = plan
    if access:
        where.append("u.access_status = %(access)s")
        params["access"] = access
    order = USER_SORTS.get(sort, USER_SORTS["joined"])
    direction = "DESC" if descending else "ASC"
    where_sql = " AND ".join(where)

    total = conn.execute(
        f"SELECT count(*) AS n FROM app_users u WHERE {where_sql}", params
    ).fetchone()
    rows = conn.execute(
        f"SELECT {_USER_COLUMNS} {_USER_JOINS} WHERE {where_sql} "
        f"ORDER BY {order} {direction} NULLS LAST, u.id LIMIT %(limit)s OFFSET %(offset)s",
        params,
    ).fetchall()
    assert total is not None
    return [_with_quota(r, feature) for r in rows], total["n"]


def get_user(
    conn: psycopg.Connection,
    user_id: UUID,
    *,
    period_start: datetime,
    window_seconds: int,
    feature: str = plans.AUTO_CAPTION,
) -> Row | None:
    row = conn.execute(
        f"SELECT {_USER_COLUMNS} {_USER_JOINS} WHERE u.id = %(id)s",
        {"id": user_id, "feature": feature, "period_start": period_start, "window": window_seconds},
    ).fetchone()
    return _with_quota(row, feature) if row else None


def recent_jobs_for_user(conn: psycopg.Connection, user_id: UUID, limit: int = 20) -> list[Row]:
    return conn.execute(
        """
        SELECT id, feature_code, status, stage, error_code, attempt_count,
               created_at, started_at, finished_at
        FROM edit_jobs WHERE user_id = %s ORDER BY created_at DESC LIMIT %s
        """,
        (user_id, limit),
    ).fetchall()


def videos_for_user(conn: psycopg.Connection, user_id: UUID) -> list[Row]:
    """Metadata only: no object key, no file name, no download link."""
    return conn.execute(
        """
        SELECT id, status, COALESCE(size_bytes, 0) + COALESCE(base_size_bytes, 0) AS size_bytes,
               duration_ms, width, height, created_at
        FROM videos WHERE user_id = %s ORDER BY created_at DESC, id DESC LIMIT 10
        """,
        (user_id,),
    ).fetchall()


def waiting_entry_for_user(conn: psycopg.Connection, user_id: UUID, email: str) -> Row | None:
    return conn.execute(
        """
        SELECT w.created_at, w.approved_at
        FROM waiting_list w WHERE w.user_id = %s OR lower(w.email) = lower(%s)
        ORDER BY w.created_at LIMIT 1
        """,
        (user_id, email),
    ).fetchone()


# ------------------------------------------------------------------------------ jobs


def list_jobs(
    conn: psycopg.Connection,
    *,
    status: str | None,
    feature: str | None,
    user_id: UUID | None,
    date_from: date | None,
    date_to: date | None,
    page: int,
    page_size: int,
) -> tuple[list[Row], int]:
    page, page_size, offset = clamp_page(page, page_size)
    where, params = ["true"], {"limit": page_size, "offset": offset}
    if status:
        where.append("j.status = %(status)s")
        params["status"] = status
    if feature:
        where.append("j.feature_code = %(feature)s")
        params["feature"] = feature
    if user_id:
        where.append("j.user_id = %(user_id)s")
        params["user_id"] = user_id
    if date_from:
        where.append("j.created_at >= %(date_from)s")
        params["date_from"] = date_from
    if date_to:  # inclusive of the whole day
        where.append("j.created_at < (%(date_to)s::date + 1)")
        params["date_to"] = date_to
    where_sql = " AND ".join(where)
    total = conn.execute(f"SELECT count(*) AS n FROM edit_jobs j WHERE {where_sql}", params).fetchone()
    rows = conn.execute(
        f"""
        SELECT j.id, j.user_id, u.email AS user_email, j.feature_code, j.status, j.stage,
               j.error_code, j.attempt_count, j.created_at, j.started_at, j.finished_at,
               EXTRACT(EPOCH FROM (j.finished_at - j.started_at))::float AS duration_seconds
        FROM edit_jobs j JOIN app_users u ON u.id = j.user_id
        WHERE {where_sql}
        ORDER BY j.created_at DESC, j.id LIMIT %(limit)s OFFSET %(offset)s
        """,
        params,
    ).fetchall()
    assert total is not None
    return rows, total["n"]


# -------------------------------------------------------------------------- activity


def activity_feed(conn: psycopg.Connection, *, before: datetime | None, limit: int) -> list[Row]:
    """Recent events from existing rows, newest first. Cursor = the `at` of the last item."""
    limit = max(1, min(MAX_PAGE_SIZE, limit))
    return conn.execute(
        """
        SELECT * FROM (
            SELECT u.created_at AS at, 'signup' AS type, u.id AS user_id, u.email AS user_email,
                   u.access_status AS detail FROM app_users u
            UNION ALL
            SELECT w.created_at, 'waiting_list', w.user_id, w.email,
                   CASE WHEN w.approved_at IS NULL THEN 'pending' ELSE 'approved' END
            FROM waiting_list w
            UNION ALL
            SELECT j.created_at, 'job_created', j.user_id, u.email, j.feature_code
            FROM edit_jobs j JOIN app_users u ON u.id = j.user_id
            UNION ALL
            SELECT j.finished_at, 'job_' || j.status, j.user_id, u.email,
                   COALESCE(j.error_code, j.feature_code)
            FROM edit_jobs j JOIN app_users u ON u.id = j.user_id
            WHERE j.finished_at IS NOT NULL
            UNION ALL
            SELECT v.created_at, 'video_saved', v.user_id, u.email, NULL
            FROM videos v JOIN app_users u ON u.id = v.user_id
        ) e
        WHERE (%(before)s::timestamptz IS NULL OR e.at < %(before)s::timestamptz)
        ORDER BY e.at DESC LIMIT %(limit)s
        """,
        {"before": before, "limit": limit},
    ).fetchall()


# ---------------------------------------------------------------------------- overview


def overview(conn: psycopg.Connection, *, period_start: datetime) -> dict[str, Any]:
    users = conn.execute(
        """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE access_status = 'active') AS active,
               count(*) FILTER (WHERE access_status = 'waitlist') AS waitlist,
               count(*) FILTER (WHERE access_status = 'suspended') AS suspended,
               count(*) FILTER (WHERE plan_code = 'free') AS free,
               count(*) FILTER (WHERE plan_code = 'pro') AS pro,
               count(*) FILTER (WHERE plan_code = 'editors_pro') AS editors_pro
        FROM app_users
        """
    ).fetchone()
    waiting = conn.execute(
        """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE approved_at IS NOT NULL) AS approved
        FROM waiting_list
        """
    ).fetchone()
    jobs = conn.execute(
        """
        SELECT count(*) FILTER (WHERE created_at >= %(p)s) AS this_month,
               count(*) FILTER (WHERE created_at >= date_trunc('day', now())) AS today,
               count(*) FILTER (WHERE created_at >= %(p)s AND status = 'succeeded') AS succeeded,
               count(*) FILTER (WHERE created_at >= %(p)s AND status = 'failed') AS failed,
               count(*) FILTER (WHERE created_at >= %(p)s AND status = 'cancelled') AS cancelled,
               count(*) FILTER (WHERE status IN ('awaiting_upload', 'queued', 'processing')) AS open
        FROM edit_jobs
        """,
        {"p": period_start},
    ).fetchone()
    videos = conn.execute(
        """
        SELECT count(*) FILTER (WHERE status = 'ready') AS ready,
               COALESCE(sum(COALESCE(size_bytes, 0) + COALESCE(base_size_bytes, 0)), 0)::bigint AS stored_bytes
        FROM videos
        """
    ).fetchone()
    per_day = conn.execute(
        """
        SELECT d::date AS day,
               count(j.id) AS created,
               count(j.id) FILTER (WHERE j.status = 'succeeded') AS succeeded,
               count(j.id) FILTER (WHERE j.status = 'failed') AS failed
        FROM generate_series(current_date - 13, current_date, interval '1 day') d
        LEFT JOIN edit_jobs j ON j.created_at >= d AND j.created_at < d + interval '1 day'
        GROUP BY d ORDER BY d
        """
    ).fetchall()
    assert users and waiting and jobs and videos
    finished = jobs["succeeded"] + jobs["failed"]
    return {
        "users": users,
        "waiting_list": waiting,
        "jobs": {**jobs, "success_rate": (jobs["succeeded"] / finished) if finished else None},
        "videos": videos,
        "jobs_per_day": per_day,
    }


# ------------------------------------------------------------------------------ health


def health(conn: psycopg.Connection, *, stale_seconds: int, window_seconds: int) -> Row:
    row = conn.execute(
        """
        SELECT
            count(*) FILTER (WHERE status = 'queued') AS queued,
            EXTRACT(EPOCH FROM (now() - min(created_at) FILTER (WHERE status = 'queued')))::float
                AS oldest_queued_seconds,
            count(*) FILTER (WHERE status = 'processing') AS processing,
            count(*) FILTER (WHERE status = 'processing'
                AND heartbeat_at < now() - make_interval(secs => %(stale)s)) AS stale_processing,
            count(*) FILTER (WHERE status = 'awaiting_upload'
                AND created_at <= now() - make_interval(secs => %(window)s)) AS abandoned_uploads,
            count(*) FILTER (WHERE status = 'failed'
                AND finished_at >= now() - interval '24 hours') AS failed_last_24h
        FROM edit_jobs
        """,
        {"stale": stale_seconds, "window": window_seconds},
    ).fetchone()
    deleting = conn.execute("SELECT count(*) AS n FROM videos WHERE status = 'deleting'").fetchone()
    assert row and deleting
    return {**row, "videos_pending_delete": deleting["n"]}


def storage_tracked(conn: psycopg.Connection) -> Row:
    """What the database believes is stored (no storage API call)."""
    videos = conn.execute(
        """
        SELECT count(*) AS videos_count, COALESCE(sum(COALESCE(size_bytes, 0) + COALESCE(base_size_bytes, 0)), 0)::bigint AS videos_bytes
        FROM videos WHERE status IN ('ready', 'deleting')
        """
    ).fetchone()
    staged = conn.execute(
        """
        SELECT COALESCE(sum(i.size_bytes), 0)::bigint AS staged_bytes
        FROM edit_job_inputs i JOIN edit_jobs j ON j.id = i.edit_job_id
        WHERE j.status IN ('queued', 'processing')
        """
    ).fetchone()
    pending = conn.execute(
        """
        SELECT COALESCE(sum((x ->> 'size_bytes')::bigint), 0)::bigint AS pending_bytes
        FROM edit_jobs j, jsonb_array_elements(j.options -> 'inputs') x
        WHERE j.status = 'awaiting_upload'
        """
    ).fetchone()
    assert videos and staged and pending
    total = videos["videos_bytes"] + staged["staged_bytes"]
    return {
        **videos,
        **staged,
        "pending_declared_bytes": pending["pending_bytes"],
        "total_bytes": total,
    }


# ------------------------------------------------------------------------- waiting list

WAITING_FILTERS = ("pending", "approved", "active", "suspended", "not_signed_in")


def list_waiting(
    conn: psycopg.Connection,
    *,
    status: str | None,
    q: str | None,
    page: int,
    page_size: int,
) -> tuple[list[Row], int]:
    page, page_size, offset = clamp_page(page, page_size)
    where, params = ["true"], {"limit": page_size, "offset": offset}
    if q and q.strip():
        where.append("w.email ILIKE %(like)s ESCAPE '!'")
        params["like"] = like_pattern(q)
    filters = {
        "pending": "(w.approved_at IS NULL AND COALESCE(u.access_status, 'x') <> 'active')",
        "approved": "w.approved_at IS NOT NULL",
        "active": "u.access_status = 'active'",
        "suspended": "u.access_status = 'suspended'",
        "not_signed_in": "u.id IS NULL",
    }
    if status in filters:
        where.append(filters[status])
    where_sql = " AND ".join(where)
    base = """
        FROM waiting_list w
        LEFT JOIN app_users u ON u.id = w.user_id OR (w.user_id IS NULL AND lower(u.email) = lower(w.email))
        LEFT JOIN neon_auth."user" nu ON nu.id = u.id
        LEFT JOIN app_users ab ON ab.id = w.approved_by
    """
    total = conn.execute(f"SELECT count(*) AS n {base} WHERE {where_sql}", params).fetchone()
    rows = conn.execute(
        f"""
        SELECT w.id, w.email, w.name, w.created_at AS joined_at, w.approved_at,
               ab.email AS approved_by_email,
               u.id AS user_id, u.access_status, u.plan_code,
               nu."emailVerified" AS email_verified,
               EXISTS (SELECT 1 FROM neon_auth.account a
                       WHERE a."userId" = u.id AND a."providerId" = 'google') AS has_google,
               EXISTS (SELECT 1 FROM edit_jobs j WHERE j.user_id = u.id) AS has_jobs
        {base} WHERE {where_sql}
        ORDER BY w.created_at DESC, w.id LIMIT %(limit)s OFFSET %(offset)s
        """,
        params,
    ).fetchall()
    assert total is not None
    for row in rows:
        row["can_activate"] = bool(row["user_id"] and row["email_verified"] and row["has_google"])
        row["access_status"] = row["access_status"] or "not_signed_in"
    return rows, total["n"]


# ---------------------------------------------------------------------------- audit log


def list_audit(conn: psycopg.Connection, *, page: int, page_size: int) -> tuple[list[Row], int]:
    page, page_size, offset = clamp_page(page, page_size)
    total = conn.execute("SELECT count(*) AS n FROM admin_audit_log").fetchone()
    rows = conn.execute(
        """
        SELECT l.id, l.action, l.details, l.created_at, l.admin_id, a.email AS admin_email,
               l.target_user_id, t.email AS target_email
        FROM admin_audit_log l
        JOIN app_users a ON a.id = l.admin_id
        LEFT JOIN app_users t ON t.id = l.target_user_id
        ORDER BY l.created_at DESC, l.id DESC LIMIT %s OFFSET %s
        """,
        (page_size, offset),
    ).fetchall()
    assert total is not None
    return rows, total["n"]


# --------------------------------------------------------------------- access changes


class AccessError(Exception):
    """A rule blocked an access change. `status_code` and the message are safe to show."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _eligibility(conn: psycopg.Connection, user_id: UUID) -> Row:
    row = conn.execute(
        """
        SELECT u.id, u.email, u.access_status,
               COALESCE(nu."emailVerified", false) AS email_verified,
               COALESCE(nu.banned, false) AS banned,
               EXISTS (SELECT 1 FROM neon_auth.account a
                       WHERE a."userId" = u.id AND a."providerId" = 'google') AS has_google,
               (SELECT role FROM app_admins ad
                 WHERE ad.user_id = u.id AND ad.revoked_at IS NULL) AS admin_role
        FROM app_users u LEFT JOIN neon_auth."user" nu ON nu.id = u.id
        WHERE u.id = %s FOR UPDATE OF u
        """,
        (user_id,),
    ).fetchone()
    if row is None:
        raise AccessError(404, "User not found.")
    return row


def set_access(
    conn: psycopg.Connection, *, admin_id: UUID, user_id: UUID, status: str
) -> Row:
    """Change one user's access. Runs in the caller's transaction and writes the audit row.

    Returns {"user_id", "from", "to", "changed"}. Re-applying the current state is a no-op.
    """
    if status not in ACCESS_STATES:
        raise AccessError(422, "Unknown access status.")
    target = _eligibility(conn, user_id)
    before = target["access_status"]
    if before == status:
        return {"user_id": user_id, "from": before, "to": status, "changed": False}

    if status == "active" and not (
        target["email_verified"] and target["has_google"] and not target["banned"]
    ):
        raise AccessError(
            409, "Only a verified, not-banned Google account can be approved."
        )
    if status != "active":
        if user_id == admin_id:
            raise AccessError(409, "You cannot change your own access.")
        if target["admin_role"] == "super_admin":
            others = conn.execute(
                """
                SELECT 1 FROM app_admins ad JOIN app_users au ON au.id = ad.user_id
                WHERE ad.role = 'super_admin' AND ad.revoked_at IS NULL
                  AND au.access_status = 'active' AND ad.user_id <> %s
                """,
                (user_id,),
            ).fetchone()
            if others is None:
                raise AccessError(409, "This is the last active super admin.")

    conn.execute(
        """
        UPDATE app_users
        SET access_status = %s, access_changed_at = now(), access_changed_by = %s
        WHERE id = %s
        """,
        (status, admin_id, user_id),
    )
    if status == "active":  # keep the waiting-list view consistent
        conn.execute(
            """
            UPDATE waiting_list SET approved_at = COALESCE(approved_at, now()),
                                    approved_by = COALESCE(approved_by, %s)
            WHERE user_id = %s OR lower(email) = lower(%s)
            """,
            (admin_id, user_id, target["email"]),
        )
    from .repository import log_admin_action

    log_admin_action(
        conn,
        admin_id=admin_id,
        action="access_change",
        target_user_id=user_id,
        details={"from": before, "to": status},
    )
    return {"user_id": user_id, "from": before, "to": status, "changed": True}


def pre_approve_email(conn: psycopg.Connection, *, admin_id: UUID, email: str) -> Row:
    """Approve an email that may not have signed in yet.

    The waiting-list row is marked approved. If an account with that email already
    exists, it is activated only when it is a verified Google account (same rule as
    the sign-in path); otherwise it stays on the waiting list and `activated` is false.
    """
    from .repository import log_admin_action

    email = email.strip().lower()
    updated = conn.execute(
        """
        UPDATE waiting_list SET approved_at = COALESCE(approved_at, now()),
                                approved_by = COALESCE(approved_by, %s)
        WHERE lower(email) = %s RETURNING id
        """,
        (admin_id, email),
    ).fetchone()
    if updated is None:
        updated = conn.execute(
            "INSERT INTO waiting_list (email, approved_at, approved_by) "
            "VALUES (%s, now(), %s) RETURNING id",
            (email, admin_id),
        ).fetchone()
    assert updated is not None

    account = conn.execute(
        "SELECT id FROM app_users WHERE lower(email) = %s", (email,)
    ).fetchone()
    activated, reason = False, None
    if account is None:
        reason = "not_signed_in"
        target_id = None
    else:
        target_id = account["id"]
        try:
            result = set_access(conn, admin_id=admin_id, user_id=target_id, status="active")
            activated = result["changed"]
        except AccessError as exc:
            if exc.status_code != 409:
                raise
            reason = "not_verified_google"
    log_admin_action(
        conn,
        admin_id=admin_id,
        action="pre_approve",
        target_user_id=target_id,
        details={"waiting_list_id": str(updated["id"]), "activated": activated},
    )
    return {"waiting_list_id": updated["id"], "activated": activated, "reason": reason}
