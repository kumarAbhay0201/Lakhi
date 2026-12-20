"""A user's finished videos (newest five) and short-lived download links."""

import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from . import repository, storage
from .auth import AuthenticatedUser, get_current_user
from .db import connection
from .jobs import run_blocking

router = APIRouter(prefix="/api/v1/videos", tags=["videos"])

KEEP_LATEST = 5


class VideoItem(BaseModel):
    id: str
    filename: str
    title: str | None = None
    size_bytes: int | None = None
    duration_ms: int | None
    width: int | None
    height: int | None
    created_at: str


class VideoListResponse(BaseModel):
    videos: list[VideoItem]


class DownloadResponse(BaseModel):
    url: str
    expires_in_seconds: int


def _list(user: AuthenticatedUser) -> VideoListResponse:
    with connection() as conn:
        rows = repository.list_ready_videos(conn, user.id, limit=KEEP_LATEST)
    return VideoListResponse(
        videos=[
            VideoItem(
                id=str(r["id"]),
                filename=r["filename"],
                title=r["title"],
                size_bytes=r["size_bytes"],
                duration_ms=r["duration_ms"],
                width=r["width"],
                height=r["height"],
                created_at=r["created_at"].isoformat(),
            )
            for r in rows
        ]
    )


def _export_name(video: repository.Row) -> str:
    """"My clip" becomes "My-clip-captioned.mp4": safe inside a header and clear in a downloads folder."""
    stem = re.sub(r"[^A-Za-z0-9]+", "-", video["title"] or video["filename"].rsplit(".", 1)[0]).strip("-")
    return f"{stem[:80] or 'video'}-captioned.mp4"


def _download(user: AuthenticatedUser, video_id: UUID, inline: bool) -> DownloadResponse:
    from .config import get_settings

    with connection() as conn:
        video = repository.get_ready_video(conn, video_id, user.id)
    if video is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Video not found.")
    # Authorised by the database row, never by a client-supplied key.
    # A preview plays the clean video when there is no export yet; a download needs the export.
    key = video["object_key"] or (video["base_object_key"] if inline else None)
    if key is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Export this video first.")
    name = video["filename"] if inline else _export_name(video)
    url = storage.presign_download(key, filename=name, inline=inline)
    return DownloadResponse(url=url, expires_in_seconds=get_settings().s3_download_url_ttl_seconds)


@router.get("", response_model=VideoListResponse)
async def list_videos(user: AuthenticatedUser = Depends(get_current_user)) -> VideoListResponse:
    return await run_blocking(_list, user)


@router.get("/{video_id}/download", response_model=DownloadResponse)
async def download_video(
    video_id: UUID, inline: bool = False, user: AuthenticatedUser = Depends(get_current_user)
) -> DownloadResponse:
    """`?inline=true` gives a link for in-page playback (the studio's preview frames)."""
    return await run_blocking(_download, user, video_id, inline)
