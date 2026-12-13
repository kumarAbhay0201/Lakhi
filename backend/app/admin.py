"""Admin authorisation.

Admin status is read from the database on every request, never from the token:
the JWT cannot carry it and a claim would outlive a revoke by up to 15 minutes.
Anyone who is not an admin gets the same 404 as an unknown route, so the admin
routes are not discoverable.
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import repository
from .auth import AuthenticatedUser, get_current_user
from .db import DatabaseNotConfiguredError, connection

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])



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
    return Admin(id=str(user.id), email=user.email, role=role)


async def require_super_admin(admin: Admin = Depends(require_admin)) -> Admin:
    if admin.role != "super_admin":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return admin


class MeResponse(BaseModel):
    role: str


@router.get("/me", response_model=MeResponse)
async def read_me(response: Response, admin: Admin = Depends(require_admin)) -> MeResponse:
    response.headers["Cache-Control"] = "no-store"
    return MeResponse(role=admin.role)
