"""Job API: create -> upload straight to storage -> start -> poll -> cancel.

The browser never sends video bytes through this API. It gets presigned PUT
URLs, uploads directly to object storage, then asks us to start the job. Every
cost guard (plan quota, open-job and rate limits, size and type rules) runs
here, *before* anything is stored or processed.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, TypeVar
from uuid import UUID, uuid4

import psycopg
import psycopg_pool
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from . import plans, repository, storage
from .auth import AuthenticatedUser, get_current_user
from .config import get_settings
from .db import DatabaseNotConfiguredError, connection
from .job_rules import JobRuleError, plan_inputs

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])

T = TypeVar("T")


class FileSpec(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0, le=10 * 1024**3)


class CreateJobRequest(BaseModel):
    feature_code: str = Field(default=plans.AUTO_CAPTION, max_length=40)
    language: str = Field(max_length=8)
    project_name: str | None = Field(default=None, max_length=60)
    clips: list[FileSpec] = Field(min_length=1, max_length=50)
    inspiration: FileSpec | None = None


class UploadTarget(BaseModel):
    kind: str
    clip_number: int | None
    filename: str
    url: str
    method: str = "PUT"
    headers: dict[str, str]


class CreateJobResponse(BaseModel):
    job_id: str
    status: str
    expires_in_seconds: int
    uploads: list[UploadTarget]


class JobStatusResponse(BaseModel):
    job_id: str
    feature_code: str
    status: str
    stage: str | None = None
    progress: int | None = None
    error_code: str | None = None
    video_id: str | None = None
    created_at: str
    finished_at: str | None = None


def _status_response(row: repository.Row, video_id: Any = None) -> JobStatusResponse:
    return JobStatusResponse(
        job_id=str(row["id"]),
        feature_code=row["feature_code"],
        status=row["status"],
        stage=row["stage"],
        progress=row.get("progress"),
        error_code=row["error_code"],
        video_id=str(video_id) if video_id else None,
        created_at=row["created_at"].isoformat(),
        finished_at=row["finished_at"].isoformat() if row["finished_at"] else None,
    )


async def run_blocking(func: Callable[..., T], *args: Any) -> T:
    """Run blocking DB/storage work in a thread and translate infrastructure errors."""
    try:
        return await run_in_threadpool(func, *args)
    except (DatabaseNotConfiguredError, storage.StorageNotConfiguredError) as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "This feature is not configured."
        ) from exc
    except (psycopg.OperationalError, psycopg_pool.PoolTimeout) as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The service is temporarily unavailable."
        ) from exc
    except storage.StorageError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "File storage is temporarily unavailable."
        ) from exc


def _clean_name(name: str | None) -> str | None:
    """A project name is shown back to the person, so keep it to plain printable text."""
    if not name:
        return None
    cleaned = " ".join("".join(ch for ch in name if ch.isprintable()).split())
    return cleaned[:60] or None


def _period_start() -> datetime:
    """Start of the current UTC calendar month (the free-plan quota period)."""
    now = datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _require_active(access_status: str | None) -> None:
    """Only approved users may start work. Viewing, cancelling and downloading stay open."""
    if access_status == "active":
        return
    detail = (
        "This account is suspended."
        if access_status == "suspended"
        else "You are on the waiting list."
    )
    raise HTTPException(status.HTTP_403_FORBIDDEN, detail)


def _create_job(user: AuthenticatedUser, body: CreateJobRequest) -> CreateJobResponse:
    settings = get_settings()

    # Cheapest checks first: nothing below touches the database or storage.
    if body.feature_code not in plans.AVAILABLE_FEATURES:
        raise HTTPException(422, "This feature is not available yet.")
    if body.language not in plans.LANGUAGES:
        raise HTTPException(422, "Unsupported caption language.")
    try:
        inputs = plan_inputs(
            [(c.filename, c.size_bytes) for c in body.clips],
            (body.inspiration.filename, body.inspiration.size_bytes) if body.inspiration else None,
            settings,
        )
    except JobRuleError as exc:
        raise HTTPException(422, str(exc)) from exc

    job_id = uuid4()
    with connection() as conn:
        repository.upsert_app_user(conn, user_id=user.id, email=user.email, display_name=user.name)
        profile = repository.lock_user(conn, user.id)  # serialises the checks below per user
        _require_active(profile["access_status"])

        if repository.count_recent_jobs(conn, user.id, seconds=3600) >= settings.job_max_creates_per_hour:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many jobs started. Try again later.")
        window = settings.job_upload_window_seconds
        if repository.count_open_jobs(conn, user.id, window_seconds=window) >= settings.job_max_open_per_user:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "You already have jobs in progress. Wait for one to finish or cancel it.",
            )
        allowed = plans.monthly_quota(profile["plan_code"], body.feature_code)
        used = repository.count_quota_used(
            conn, user.id, body.feature_code, period_start=_period_start(), window_seconds=window
        )
        if used >= allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Monthly limit reached for your plan.")

        stored_inputs: list[dict[str, Any]] = []
        uploads: list[UploadTarget] = []
        for item in inputs:
            key = storage.input_key(
                user.id, job_id, clip_number=item.clip_number, extension=item.extension
            )
            stored_inputs.append(
                {
                    "input_type": item.input_type,
                    "clip_number": item.clip_number,
                    "filename": item.filename,
                    "content_type": item.content_type,
                    "size_bytes": item.size_bytes,
                    "object_key": key,
                }
            )
            uploads.append(
                UploadTarget(
                    kind=item.input_type,
                    clip_number=item.clip_number,
                    filename=item.filename,
                    url=storage.presign_upload(
                        key, content_type=item.content_type, size_bytes=item.size_bytes
                    ),
                    headers={"Content-Type": item.content_type},
                )
            )

        repository.insert_job(
            conn,
            job_id=job_id,
            user_id=user.id,
            feature_code=body.feature_code,
            options={
                "language": body.language,
                "project_name": _clean_name(body.project_name),
                "output": {
                    "width": settings.output_width,
                    "height": settings.output_height,
                    "fps": settings.output_fps,
                },
                "inputs": stored_inputs,
            },
        )
    return CreateJobResponse(
        job_id=str(job_id),
        status="awaiting_upload",
        expires_in_seconds=settings.s3_upload_url_ttl_seconds,
        uploads=uploads,
    )


def _start_job(user: AuthenticatedUser, job_id: UUID) -> JobStatusResponse:
    settings = get_settings()
    with connection() as conn:
        job = repository.get_job(conn, job_id, user.id)
        access = repository.get_access_status(conn, user.id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
    if job["status"] in ("queued", "processing", "succeeded"):
        return _status_response(job)  # starting twice is harmless
    if job["status"] != "awaiting_upload":
        raise HTTPException(status.HTTP_409_CONFLICT, "This job can no longer be started.")
    _require_active(access)
    age = (datetime.now(UTC) - job["created_at"]).total_seconds()
    if age > settings.job_upload_window_seconds:
        raise HTTPException(status.HTTP_410_GONE, "The upload window expired. Create a new job.")

    # Trust storage, not the browser: every declared file must exist with the declared size.
    verified: list[dict[str, Any]] = []
    missing: list[str] = []
    bucket = storage.get_bucket()
    for item in job["options"]["inputs"]:
        info = storage.head_object(item["object_key"])
        if info is None:
            missing.append(item["filename"])
            continue
        if info.size_bytes != item["size_bytes"] or info.content_type != item["content_type"]:
            storage.delete_object(item["object_key"])  # do not keep a mismatched upload
            raise HTTPException(
                422,
                f"'{item['filename']}' did not upload as declared. Upload it again.",
            )
        verified.append({**item, "bucket_name": bucket})
    if missing:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Some files have not finished uploading: " + ", ".join(missing)
        )

    with connection() as conn:
        queued = repository.register_inputs_and_queue(
            conn,
            job_id=job_id,
            user_id=user.id,
            inputs=verified,
            window_seconds=settings.job_upload_window_seconds,
        )
        if not queued:
            raise HTTPException(status.HTTP_409_CONFLICT, "This job can no longer be started.")
        return _status_response(repository.get_job(conn, job_id, user.id))  # type: ignore[arg-type]


def _get_job(user: AuthenticatedUser, job_id: UUID) -> JobStatusResponse:
    with connection() as conn:
        job = repository.get_job(conn, job_id, user.id)
        if job is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
        if job["feature_code"] == repository.RENDER:
            return _status_response(job, job["options"].get("video_id"))
        video = repository.get_video_for_job(conn, job_id, user.id) if job["status"] == "succeeded" else None
        return _status_response(job, video["id"] if video else None)


def _cancel_job(user: AuthenticatedUser, job_id: UUID) -> JobStatusResponse:
    with connection() as conn:
        cancelled = repository.cancel_job(conn, job_id, user.id)
        if cancelled is None:
            job = repository.get_job(conn, job_id, user.id)
            if job is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
            return _status_response(job)  # already finished: report, do not error
        result = _status_response(cancelled)
    if cancelled["worker_id"] is None:
        # Not claimed by a worker: nothing will use these files, free them now.
        try:
            storage.delete_prefix(storage.staging_prefix(user.id, job_id))
        except storage.StorageError:
            pass  # the maintenance sweep retries
    return result


@router.post("", response_model=CreateJobResponse, status_code=status.HTTP_201_CREATED)
async def create_job(
    body: CreateJobRequest, user: AuthenticatedUser = Depends(get_current_user)
) -> CreateJobResponse:
    return await run_blocking(_create_job, user, body)


def _recent_jobs(user: AuthenticatedUser, limit: int) -> dict[str, Any]:
    with connection() as conn:
        rows = repository.list_jobs_for_user(conn, user.id, limit=limit)
    return {
        "jobs": [
            {
                "job_id": str(r["id"]),
                "feature_code": r["feature_code"],
                "status": r["status"],
                "stage": r["stage"],
                "error_code": r["error_code"],
                "video_id": str(r["video_id"]) if r["video_id"] else None,
                "created_at": r["created_at"].isoformat(),
                "finished_at": r["finished_at"].isoformat() if r["finished_at"] else None,
            }
            for r in rows
        ]
    }


@router.get("")
async def list_my_jobs(
    limit: int = Query(5, ge=1, le=20), user: AuthenticatedUser = Depends(get_current_user)
) -> dict[str, Any]:
    return await run_blocking(_recent_jobs, user, limit)


@router.post("/{job_id}/start", response_model=JobStatusResponse)
async def start_job(
    job_id: UUID, user: AuthenticatedUser = Depends(get_current_user)
) -> JobStatusResponse:
    return await run_blocking(_start_job, user, job_id)


@router.get("/{job_id}", response_model=JobStatusResponse)
async def read_job(
    job_id: UUID, user: AuthenticatedUser = Depends(get_current_user)
) -> JobStatusResponse:
    return await run_blocking(_get_job, user, job_id)


@router.post("/{job_id}/cancel", response_model=JobStatusResponse)
async def cancel_job(
    job_id: UUID, user: AuthenticatedUser = Depends(get_current_user)
) -> JobStatusResponse:
    return await run_blocking(_cancel_job, user, job_id)
