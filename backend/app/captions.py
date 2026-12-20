"""Read and save the captions of one video: the data behind the review room."""

import re
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from . import repository, storage
from .auth import AuthenticatedUser, get_current_user
from .db import connection
from .jobs import JobStatusResponse, _require_active, _status_response, run_blocking

router = APIRouter(prefix="/api/v1/videos", tags=["captions"])

MAX_LINES = 600
MAX_WORDS = 4000
PLAYER_LINK_SECONDS = 2 * 60 * 60  # the player keeps seeking for as long as the page is open
MAX_SECONDS = 3600.0  # far above the 3 minute product limit; only blocks absurd input


class WordIn(BaseModel):
    text: str = Field(min_length=1, max_length=40)
    start: float = Field(ge=0, le=MAX_SECONDS)
    end: float = Field(ge=0, le=MAX_SECONDS)

    @model_validator(mode="after")
    def _ordered(self) -> "WordIn":
        if self.end < self.start:
            raise ValueError("a word cannot end before it starts")
        return self


class LineIn(BaseModel):
    id: int = Field(ge=0, le=1_000_000)
    words: list[WordIn] = Field(min_length=1, max_length=12)


class LookIn(BaseModel):
    style: Literal[
        "clean", "bold", "highlight", "boxed", "minimal",
        "montserrat", "karaoke", "hormozi", "neon", "editorial", "sticker", "typewriter", "handwritten", "marker",
    ]
    size: Literal["s", "m", "l"]
    position: Literal["top", "middle", "bottom"]


class SaveCaptions(BaseModel):
    lines: list[LineIn] = Field(min_length=1, max_length=MAX_LINES)
    look: LookIn
    revision: int = Field(ge=1)

    @model_validator(mode="after")
    def _bounded(self) -> "SaveCaptions":
        if sum(len(line.words) for line in self.lines) > MAX_WORDS:
            raise ValueError("too many words")
        return self


class CaptionsResponse(BaseModel):
    name: str
    duration: float
    look: dict[str, Any]
    lines: list[dict[str, Any]]
    revision: int
    exported_revision: int | None = None
    video_url: str
    video_url_expires_in_seconds: int


class SavedResponse(BaseModel):
    revision: int


def _name(row: repository.Row) -> str:
    if row["title"]:
        return row["title"]
    stem = re.sub(r"\.[^.]+$", "", row["filename"])
    return re.sub(r"[_-]+", " ", stem).strip() or "Untitled video"


def _read(user: AuthenticatedUser, video_id: UUID) -> CaptionsResponse:
    with connection() as conn:
        row = repository.get_captions(conn, video_id, user.id)
    if row is None or not row["base_object_key"]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Video not found.")
    # The link is built from the database row, never from anything the browser sent.
    url = storage.presign_download(
        row["base_object_key"], filename="video.mp4", inline=True, expires_in=PLAYER_LINK_SECONDS
    )
    lines = row["words"]
    ends = [w["end"] for line in lines for w in line["words"]]
    duration = (row["duration_ms"] or 0) / 1000 or (max(ends) if ends else 0.0)
    return CaptionsResponse(
        name=_name(row),
        duration=duration,
        look=row["style"],
        lines=lines,
        revision=row["revision"],
        exported_revision=row["exported_revision"],
        video_url=url,
        video_url_expires_in_seconds=PLAYER_LINK_SECONDS,
    )


def _save(user: AuthenticatedUser, video_id: UUID, body: SaveCaptions) -> SavedResponse:
    with connection() as conn:
        revision = repository.save_captions(
            conn,
            video_id=video_id,
            user_id=user.id,
            lines=[line.model_dump() for line in body.lines],
            look=body.look.model_dump(),
            revision=body.revision,
        )
        if revision is None:
            exists = repository.get_captions(conn, video_id, user.id)
            if exists is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Video not found.")
            raise HTTPException(
                status.HTTP_409_CONFLICT, "These captions changed in another tab. Reload to continue."
            )
    return SavedResponse(revision=revision)


MAX_OPEN_EXPORTS = 2
MAX_EXPORTS_PER_HOUR = 10
MAX_EXPORTS_PER_VIDEO = 20


def _export(user: AuthenticatedUser, video_id: UUID) -> JobStatusResponse:
    """Queue a render of the saved captions. Asking twice while one is running returns the same job."""
    with connection() as conn:
        profile = repository.lock_user(conn, user.id)  # serialises the checks below per user
        _require_active(profile["access_status"])
        captions = repository.get_captions(conn, video_id, user.id)
        if captions is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Video not found.")
        running = repository.open_render_for_video(conn, user.id, video_id)
        if running is not None:
            return _status_response(running, video_id)
        counts = repository.render_counts(conn, user.id, video_id)
        if counts["open_for_user"] >= MAX_OPEN_EXPORTS:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Two exports are already running. Wait for one to finish.")
        if counts["last_hour"] >= MAX_EXPORTS_PER_HOUR:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many exports this hour. Try again later.")
        if counts["for_video"] >= MAX_EXPORTS_PER_VIDEO:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "This video has reached its export limit.")
        job = repository.insert_render_job(
            conn, user_id=user.id, video_id=video_id, revision=captions["revision"]
        )
        return _status_response(job, video_id)


@router.post("/{video_id}/export", response_model=JobStatusResponse, status_code=status.HTTP_202_ACCEPTED)
async def export_video(
    video_id: UUID, user: AuthenticatedUser = Depends(get_current_user)
) -> JobStatusResponse:
    """Burn the saved captions into the video. Poll `GET /jobs/{job_id}` for progress."""
    return await run_blocking(_export, user, video_id)


@router.get("/{video_id}/captions", response_model=CaptionsResponse)
async def read_captions(
    video_id: UUID, user: AuthenticatedUser = Depends(get_current_user)
) -> CaptionsResponse:
    return await run_blocking(_read, user, video_id)


@router.put("/{video_id}/captions", response_model=SavedResponse)
async def save_captions(
    video_id: UUID, body: SaveCaptions, user: AuthenticatedUser = Depends(get_current_user)
) -> SavedResponse:
    return await run_blocking(_save, user, video_id, body)
