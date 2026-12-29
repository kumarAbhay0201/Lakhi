"""The signed-in user's own account summary: access, plan and this month's quota.

The studio and the account menu read this to decide what to show. It uses the same
quota SQL as job creation, so what the page shows is what the API enforces.
"""

from typing import Any

from fastapi import APIRouter, Depends, Response

from . import mail, plans, repository
from .auth import AuthenticatedUser, get_current_user
from .config import get_settings
from .db import connection
from .jobs import _period_start, run_blocking

router = APIRouter(prefix="/api/v1/me", tags=["me"])


def _load(user: AuthenticatedUser) -> dict[str, Any]:
    settings = get_settings()
    window = settings.job_upload_window_seconds
    start = _period_start()
    resets = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    with connection() as conn:
        profile = repository.get_profile(conn, user.id)
        if profile is None:
            # Signed in but never registered: same as a new waiting-list member.
            profile = {"access_status": "waitlist", "plan_code": "free"}
            used, open_jobs, videos, admin_role = 0, 0, 0, None
        else:
            used = repository.count_quota_used(
                conn, user.id, plans.AUTO_CAPTION, period_start=start, window_seconds=window
            )
            open_jobs = repository.count_open_jobs(conn, user.id, window_seconds=window)
            videos = repository.count_ready_videos(conn, user.id)
            admin_role = repository.get_admin_role(conn, user.id)
    limit = plans.monthly_quota(profile["plan_code"], plans.AUTO_CAPTION)
    return {
        "access_status": profile["access_status"],
        "plan_code": profile["plan_code"],
        "admin_role": admin_role,
        "quota": {plans.AUTO_CAPTION: {"used": used, "limit": limit, "remaining": max(0, limit - used)}},
        "period": {"starts_at": start.isoformat(), "resets_at": resets.isoformat()},
        "open_jobs": open_jobs,
        "ready_videos": videos,
        "limits": {
            "max_clips": settings.job_max_clips,
            "max_clip_bytes": settings.job_max_clip_size_bytes,
            "max_total_bytes": settings.job_max_total_size_bytes,
            "max_total_seconds": settings.video_max_duration_seconds,
        },
    }


@router.get("")
async def read_me(response: Response, user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    summary = await run_blocking(_load, user)
    if summary["access_status"] == "active":
        # Once per person, the first time they are in the studio. Never fails the request.
        await run_blocking(mail.send_welcome_if_due, user.id)
    return summary
