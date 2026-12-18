"""Admin authorisation.

Admin status is read from the database on every request, never from the token:
the JWT cannot carry it and a claim would outlive a revoke by up to 15 minutes.
Anyone who is not an admin gets the same 404 as an unknown route, so the admin
routes are not discoverable.
"""

import re
import threading
import time
from collections import defaultdict, deque
from datetime import UTC, date, datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from . import admin_queries as queries
from . import plans, repository, storage
from .auth import AuthenticatedUser, get_current_user
from .config import get_settings
from .db import DatabaseNotConfiguredError, connection
from .jobs import _period_start, run_blocking


async def _no_store(response: Response) -> None:
    """Admin data is private: never let a browser or CDN cache it."""
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/v1/admin", tags=["admin"], dependencies=[Depends(_no_store)])

# --- rate limiting -------------------------------------------------------------------
# A sliding window per admin and bucket. It lives in process memory, so on serverless
# each warm instance counts separately: a cheap brake on runaway clients, not a hard cap.
READ_LIMIT_PER_MINUTE = 120
WRITE_LIMIT_PER_MINUTE = 20
_hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def _rate_limit(admin_id: str, bucket: str, limit: int) -> None:
    now = time.monotonic()
    hits = _hits[(admin_id, bucket)]
    while hits and now - hits[0] > 60:
        hits.popleft()
    if len(hits) >= limit:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Slow down.")
    hits.append(now)



def _lookup_role(user: AuthenticatedUser) -> str | None:
    try:
        with connection() as conn:
            return repository.get_admin_role(conn, user.id)
    except DatabaseNotConfiguredError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Storage is not configured."
        ) from exc


class Admin(BaseModel):
    id: str
    email: str
    role: str


async def require_admin(user: AuthenticatedUser = Depends(get_current_user)) -> Admin:
    role = await run_in_threadpool(_lookup_role, user)
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    _rate_limit(str(user.id), "read", READ_LIMIT_PER_MINUTE)
    return Admin(id=str(user.id), email=user.email, role=role)


async def require_super_admin(admin: Admin = Depends(require_admin)) -> Admin:
    if admin.role != "super_admin":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return admin


class MeResponse(BaseModel):
    role: str


async def require_writer(admin: Admin = Depends(require_super_admin)) -> Admin:
    """Super admin, within the (smaller) write rate limit."""
    _rate_limit(admin.id, "write", WRITE_LIMIT_PER_MINUTE)
    return admin


@router.get("/me", response_model=MeResponse)
async def read_me(admin: Admin = Depends(require_admin)) -> MeResponse:
    return MeResponse(role=admin.role)


# ------------------------------------------------------------------------------ helpers


def _page(items: list[Any], total: int, page: int, page_size: int) -> dict[str, Any]:
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def _period() -> dict[str, str]:
    start = _period_start()
    resets = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    return {"starts_at": start.isoformat(), "resets_at": resets.isoformat()}


def _quota_args() -> dict[str, Any]:
    return {
        "period_start": _period_start(),
        "window_seconds": get_settings().job_upload_window_seconds,
    }


Page = Query(1, ge=1, le=100_000)
PageSize = Query(queries.DEFAULT_PAGE_SIZE, ge=1, le=queries.MAX_PAGE_SIZE)
PlanName = Literal["free", "pro", "editors_pro"]
AccessName = Literal["waitlist", "active", "suspended"]
JobStatus = Literal["awaiting_upload", "queued", "processing", "succeeded", "failed", "cancelled"]
WaitingFilter = Literal["pending", "approved", "active", "suspended", "not_signed_in"]


# ------------------------------------------------------------------------------- reads


def _overview() -> dict[str, Any]:
    with connection() as conn:
        data = queries.overview(conn, period_start=_period_start())
    data["period"] = _period()
    data["quota_limits"] = {
        plan: plans.monthly_quota(plan, plans.AUTO_CAPTION) for plan in plans.PLANS
    }
    return data


@router.get("/overview")
async def read_overview(_: Admin = Depends(require_admin)) -> dict[str, Any]:
    return await run_blocking(_overview)


def _users(
    q: str | None, plan: str | None, access: str | None, sort: str, descending: bool,
    page: int, page_size: int,
) -> dict[str, Any]:
    with connection() as conn:
        rows, total = queries.list_users(
            conn, q=q, plan=plan, access=access, sort=sort, descending=descending,
            page=page, page_size=page_size, **_quota_args(),
        )
    return {**_page(rows, total, page, page_size), "period": _period()}


@router.get("/users")
async def read_users(
    q: str | None = Query(None, max_length=100),
    plan: PlanName | None = None,
    access: AccessName | None = None,
    sort: Literal["joined", "email", "used", "last_job", "last_sign_in"] = "joined",
    order: Literal["asc", "desc"] = "desc",
    page: int = Page,
    page_size: int = PageSize,
    _: Admin = Depends(require_admin),
) -> dict[str, Any]:
    return await run_blocking(_users, q, plan, access, sort, order == "desc", page, page_size)


def _user_detail(admin: Admin, user_id: UUID) -> dict[str, Any]:
    with connection() as conn:
        user = queries.get_user(conn, user_id, **_quota_args())
        if user is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
        repository.log_admin_action(
            conn, admin_id=UUID(admin.id), action="view_user", target_user_id=user_id
        )
        return {
            "user": user,
            "period": _period(),
            "waiting_list": queries.waiting_entry_for_user(conn, user_id, user["email"]),
            "jobs": queries.recent_jobs_for_user(conn, user_id),
            "videos": queries.videos_for_user(conn, user_id),
        }


@router.get("/users/{user_id}")
async def read_user(user_id: UUID, admin: Admin = Depends(require_admin)) -> dict[str, Any]:
    return await run_blocking(_user_detail, admin, user_id)


def _jobs(
    status_: str | None, feature: str | None, user_id: UUID | None,
    date_from: date | None, date_to: date | None, page: int, page_size: int,
) -> dict[str, Any]:
    with connection() as conn:
        rows, total = queries.list_jobs(
            conn, status=status_, feature=feature, user_id=user_id, date_from=date_from,
            date_to=date_to, page=page, page_size=page_size,
        )
    return _page(rows, total, page, page_size)


@router.get("/jobs")
async def read_jobs(
    status_filter: JobStatus | None = Query(None, alias="status"),
    feature: str | None = Query(None, max_length=40),
    user: UUID | None = None,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    page: int = Page,
    page_size: int = PageSize,
    _: Admin = Depends(require_admin),
) -> dict[str, Any]:
    return await run_blocking(
        _jobs, status_filter, feature, user, date_from, date_to, page, page_size
    )


def _activity(before: datetime | None, limit: int) -> dict[str, Any]:
    with connection() as conn:
        rows = queries.activity_feed(conn, before=before, limit=limit)
    next_before = rows[-1]["at"].isoformat() if len(rows) == limit else None
    return {"items": rows, "next_before": next_before}


@router.get("/activity")
async def read_activity(
    before: datetime | None = None,
    limit: int = Query(50, ge=1, le=queries.MAX_PAGE_SIZE),
    _: Admin = Depends(require_admin),
) -> dict[str, Any]:
    return await run_blocking(_activity, before, limit)


def _health() -> dict[str, Any]:
    settings = get_settings()
    with connection() as conn:
        data = queries.health(
            conn,
            stale_seconds=settings.job_stale_heartbeat_seconds,
            window_seconds=settings.job_upload_window_seconds,
        )
    return {**data, "checked_at": datetime.now(UTC).isoformat()}


@router.get("/health")
async def read_health(_: Admin = Depends(require_admin)) -> dict[str, Any]:
    return await run_blocking(_health)


# --- storage monitor -------------------------------------------------------------------
# Listing the bucket costs requests, so the measurement is cached in process. `refresh`
# bypasses the cache, but never more than once every MIN_REFRESH_SECONDS.
MIN_REFRESH_SECONDS = 30
_measure_lock = threading.Lock()
_measured: dict[str, Any] = {"at": 0.0, "data": None, "stamp": None}


def _storage_level(ratio: float | None) -> str:
    settings = get_settings()
    if ratio is None:
        return "unknown"
    if ratio >= settings.storage_critical_ratio:
        return "critical"
    if ratio >= settings.storage_warn_ratio:
        return "warn"
    return "ok"


def _measure_bucket(force: bool) -> tuple[dict[str, Any] | None, str | None]:
    """(measurement, problem). Serves the cache when fresh; on failure serves the last good value."""
    settings = get_settings()
    with _measure_lock:
        age = time.monotonic() - _measured["at"]
        fresh = _measured["data"] is not None and age < settings.storage_measure_cache_seconds
        if _measured["data"] is not None and (
            (fresh and not force) or (force and age < MIN_REFRESH_SECONDS)
        ):
            return _measured["data"], None
        try:
            data = storage.bucket_usage(max_objects=settings.storage_list_max_objects)
        except storage.StorageNotConfiguredError:
            return None, "not_configured"
        except storage.StorageError:
            return _measured["data"], "unavailable"
        data["measured_at"] = datetime.now(UTC).isoformat()
        _measured.update(at=time.monotonic(), data=data)
        return data, None


def _storage(force: bool) -> dict[str, Any]:
    settings = get_settings()
    with connection() as conn:
        tracked = queries.storage_tracked(conn)
    measured, problem = _measure_bucket(force)
    capacity = settings.storage_capacity_bytes
    used = measured["total_bytes"] if measured else tracked["total_bytes"]
    ratio = (used / capacity) if capacity > 0 else None
    notes = []
    if measured is None:
        notes.append("Bucket not measured; showing what the database tracks.")
    elif measured["truncated"]:
        notes.append("The bucket has more objects than were scanned; real usage is higher.")
    if problem == "unavailable":
        notes.append("Storage could not be reached; showing the last measurement.")
    notes.append(
        "Files in staging expire about 1 to 2 days after upload. "
        "R2 stops counting an object once it is deleted; the billed figure is in the Cloudflare dashboard."
    )
    return {
        "capacity_bytes": capacity,
        "used_bytes": used,
        "used_source": "measured" if measured else "tracked",
        "used_ratio": ratio,
        "remaining_bytes": max(0, capacity - used),
        "level": _storage_level(ratio),
        "warn_ratio": settings.storage_warn_ratio,
        "critical_ratio": settings.storage_critical_ratio,
        "measured": measured,
        "tracked": tracked,
        "problem": problem,
        "notes": notes,
    }


@router.get("/storage")
async def read_storage(
    refresh: bool = False, _: Admin = Depends(require_admin)
) -> dict[str, Any]:
    return await run_blocking(_storage, refresh)


def _waiting(status_: str | None, q: str | None, page: int, page_size: int) -> dict[str, Any]:
    with connection() as conn:
        rows, total = queries.list_waiting(conn, status=status_, q=q, page=page, page_size=page_size)
    return _page(rows, total, page, page_size)


@router.get("/waiting-list")
async def read_waiting_list(
    status_filter: WaitingFilter | None = Query(None, alias="status"),
    q: str | None = Query(None, max_length=100),
    page: int = Page,
    page_size: int = PageSize,
    _: Admin = Depends(require_admin),
) -> dict[str, Any]:
    return await run_blocking(_waiting, status_filter, q, page, page_size)


def _audit(page: int, page_size: int) -> dict[str, Any]:
    with connection() as conn:
        rows, total = queries.list_audit(conn, page=page, page_size=page_size)
    return _page(rows, total, page, page_size)


@router.get("/audit")
async def read_audit(
    page: int = Page, page_size: int = PageSize, _: Admin = Depends(require_super_admin)
) -> dict[str, Any]:
    return await run_blocking(_audit, page, page_size)


# ------------------------------------------------------------------------ approve access
# The only write actions in v1. Super admin only, one transaction and one audit row each.

_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")


class AccessBody(BaseModel):
    status: AccessName


class BulkAccessBody(BaseModel):
    user_ids: list[UUID] = Field(min_length=1, max_length=50)
    status: AccessName

    @field_validator("user_ids")
    @classmethod
    def _unique(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("user_ids must be unique")
        return value


class PreApproveBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def _valid(cls, value: str) -> str:
        value = value.strip().lower()
        if not _EMAIL.match(value):
            raise ValueError("enter a valid email address")
        return value


def _set_access_many(admin: Admin, user_ids: list[UUID], new_status: str) -> dict[str, Any]:
    results = []
    try:
        with connection() as conn:  # one transaction: any failure rolls everything back
            for user_id in sorted(user_ids, key=str):  # stable lock order, no deadlocks
                results.append(
                    queries.set_access(
                        conn, admin_id=UUID(admin.id), user_id=user_id, status=new_status
                    )
                )
    except queries.AccessError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc
    return {"results": results, "changed": sum(1 for r in results if r["changed"])}


@router.post("/users/access/bulk")
async def set_access_bulk(
    body: BulkAccessBody, admin: Admin = Depends(require_writer)
) -> dict[str, Any]:
    return await run_blocking(_set_access_many, admin, body.user_ids, body.status)


@router.post("/users/{user_id}/access")
async def set_user_access(
    user_id: UUID, body: AccessBody, admin: Admin = Depends(require_writer)
) -> dict[str, Any]:
    return await run_blocking(_set_access_many, admin, [user_id], body.status)


def _pre_approve(admin: Admin, email: str) -> dict[str, Any]:
    try:
        with connection() as conn:
            return queries.pre_approve_email(conn, admin_id=UUID(admin.id), email=email)
    except queries.AccessError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


@router.post("/waiting-list/pre-approve")
async def pre_approve(
    body: PreApproveBody, admin: Admin = Depends(require_writer)
) -> dict[str, Any]:
    return await run_blocking(_pre_approve, admin, body.email)
