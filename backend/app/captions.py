"""Read and save the captions of one video: the data behind the review room."""

import re
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from . import repository, storage
from .auth import AuthenticatedUser, get_current_user
from .db import connection
from .jobs import run_blocking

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
    style: Literal["clean", "bold", "highlight", "boxed", "minimal"]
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
