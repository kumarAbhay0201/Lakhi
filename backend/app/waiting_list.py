import psycopg
import psycopg_pool
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import repository
from .auth import AuthenticatedUser, get_current_user
from .db import DatabaseNotConfiguredError, connection

router = APIRouter(prefix="/api/v1/waiting-list", tags=["waiting-list"])


class WaitingListEntry(BaseModel):
    id: str
    email: str
    name: str | None = None
    provider: str = "google"
    provider_subject: str | None = None
    created_at: str


class WaitingListResponse(BaseModel):
    success: bool
    message: str
    entry: WaitingListEntry
    already_registered: bool = False


def _register(user: AuthenticatedUser) -> tuple[repository.Row, bool]:
    """Blocking: runs in a worker thread, in a single transaction."""
    with connection() as conn:
        google_subject = repository.get_google_account_id(conn, user.id)
        if google_subject is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Google authentication is required."
            )
        repository.upsert_app_user(
            conn, user_id=user.id, email=user.email, display_name=user.name
        )
        return repository.add_to_waiting_list(
            conn,
            user_id=user.id,
            email=user.email,
            name=user.name,
            provider="google",
            provider_subject=google_subject,
        )


@router.post("/google", response_model=WaitingListResponse)
async def register_google_waiting_list(
    user: AuthenticatedUser = Depends(get_current_user),
) -> WaitingListResponse:
    try:
        row, created = await run_in_threadpool(_register, user)
    except DatabaseNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Waiting list storage is not configured.",
        ) from exc
    except psycopg.errors.UniqueViolation as exc:
        # The email already belongs to a different account id.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This email is already registered to another account.",
        ) from exc
    except (psycopg.OperationalError, psycopg_pool.PoolTimeout) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Waiting list service is temporarily unavailable.",
        ) from exc

    entry = WaitingListEntry(
        id=str(row["id"]),
        email=row["email"],
        name=row["name"],
        provider=row["provider"],
        provider_subject=row["provider_subject"],
        created_at=row["created_at"].isoformat(),
    )
    if created:
        return WaitingListResponse(
            success=True, message="Successfully joined the waiting list.", entry=entry
        )
    return WaitingListResponse(
        success=True,
        message="This email is already on the waiting list.",
        entry=entry,
        already_registered=True,
    )
