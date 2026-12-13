"""Pure rules for a job request: what files are acceptable, before anything is stored.

Nothing here touches the network or the database, so every cost-saving rule is
cheap to test. The browser's claims (sizes, names) are only ever *requests*;
the API re-checks sizes against storage and the worker re-probes the media.
"""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

from .config import Settings

# extension -> the one content type we sign for it
CONTENT_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
}

_CONTROL = re.compile(r"[\x00-\x1f\x7f\"\\]")


class JobRuleError(ValueError):
    """The request breaks a rule; the message is safe to show the user."""


@dataclass(frozen=True)
class PlannedInput:
    input_type: str  # 'clip' | 'inspiration'
    clip_number: int | None
    filename: str  # sanitized display name
    extension: str
    content_type: str
    size_bytes: int


def sanitize_filename(raw: str) -> str:
    """A display-only name: no directories, control characters or quotes."""
    name = PureWindowsPath(PurePosixPath(raw).name).name
    name = _CONTROL.sub("", name).strip().strip(".")
    return name[:100]


def _extension(filename: str) -> str:
    suffix = PurePosixPath(filename).suffix.lower()
    if suffix not in CONTENT_TYPES:
        allowed = ", ".join(sorted(CONTENT_TYPES))
        raise JobRuleError(f"'{filename}' is not a supported video type. Use one of: {allowed}.")
    return suffix


def plan_inputs(
    clips: list[tuple[str, int]],
    inspiration: tuple[str, int] | None,
    settings: Settings,
) -> list[PlannedInput]:
    """Validate the declared files and return them in processing order.

    Clips must be named 1, 2, 3 ... with no gaps (e.g. `1.mp4`, `2.mov`).
    """
    if not clips:
        raise JobRuleError("Add at least one clip.")
    if len(clips) > settings.job_max_clips:
        raise JobRuleError(f"At most {settings.job_max_clips} clips are allowed.")

    planned: list[PlannedInput] = []
    for raw_name, size in clips:
        name = sanitize_filename(raw_name)
        if not name:
            raise JobRuleError("A clip has an invalid file name.")
        extension = _extension(name)
        stem = PurePosixPath(name).stem
        if not (stem.isascii() and stem.isdigit()) or str(int(stem)) != stem:
            raise JobRuleError(f"'{name}' must be named with its clip number, like 1{extension}.")
        if size <= 0:
            raise JobRuleError(f"'{name}' is empty.")
        if size > settings.job_max_clip_size_bytes:
            limit_mb = settings.job_max_clip_size_bytes // (1024 * 1024)
            raise JobRuleError(f"'{name}' is larger than the {limit_mb} MB clip limit.")
        planned.append(
            PlannedInput("clip", int(stem), name, extension, CONTENT_TYPES[extension], size)
        )

    numbers = sorted(item.clip_number for item in planned if item.clip_number is not None)
    if numbers != list(range(1, len(planned) + 1)):
        raise JobRuleError("Clips must be numbered 1, 2, 3 ... in order, with no gaps or repeats.")
    planned.sort(key=lambda item: item.clip_number or 0)

    if inspiration is not None:
        raw_name, size = inspiration
        name = sanitize_filename(raw_name)
        if not name:
            raise JobRuleError("The inspiration video has an invalid file name.")
        extension = _extension(name)
        if size <= 0:
            raise JobRuleError("The inspiration video is empty.")
        if size > settings.job_max_inspiration_size_bytes:
            limit_mb = settings.job_max_inspiration_size_bytes // (1024 * 1024)
            raise JobRuleError(f"The inspiration video is larger than the {limit_mb} MB limit.")
        planned.append(
            PlannedInput("inspiration", None, name, extension, CONTENT_TYPES[extension], size)
        )

    if sum(item.size_bytes for item in planned) > settings.job_max_total_size_bytes:
        limit_mb = settings.job_max_total_size_bytes // (1024 * 1024)
        raise JobRuleError(f"The files together are larger than the {limit_mb} MB limit.")
    return planned


def check_total_duration(clip_durations_seconds: list[float], settings: Settings) -> None:
    """Worker-side: the combined source-clip length (inspiration excluded) must fit the cap."""
    total = sum(clip_durations_seconds)
    if total > settings.video_max_duration_seconds:
        raise JobRuleError(
            f"The clips total {total:.0f} s; the limit is {settings.video_max_duration_seconds:.0f} s."
        )
