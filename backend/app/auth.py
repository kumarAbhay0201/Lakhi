"""Verification of Neon Auth (Managed Better Auth) JWTs.

The browser obtains a 15-minute EdDSA-signed JWT from the auth client and
sends it as `Authorization: Bearer <jwt>`. We verify the signature against the
auth service's public JWKS and check issuer, audience and expiry. Both `iss`
and `aud` are the *origin* of the auth URL, not the full URL.
"""

from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlsplit
from uuid import UUID

import jwt
from fastapi import Header, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from jwt import PyJWKClient

from .config import get_settings


@dataclass(frozen=True)
class AuthenticatedUser:
    id: UUID
    email: str
    name: str | None


@lru_cache
def _jwks_client(jwks_url: str) -> PyJWKClient:
    # PyJWKClient caches the fetched keys and refetches on an unknown `kid`.
    return PyJWKClient(jwks_url, cache_keys=True, timeout=10)


def _verify_token(token: str) -> AuthenticatedUser:
    """Blocking: may fetch the JWKS over the network."""
    base_url = get_settings().neon_auth_base_url.rstrip("/")
    if not base_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        )
    parts = urlsplit(base_url)
    origin = f"{parts.scheme}://{parts.netloc}"

    try:
        signing_key = _jwks_client(f"{base_url}/.well-known/jwks.json").get_signing_key_from_jwt(
            token
        )
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["EdDSA"],
            issuer=origin,
            audience=origin,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except jwt.PyJWKClientConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable.",
        ) from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session."
        ) from exc

    try:
        user_id = UUID(str(claims["sub"]))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session."
        ) from exc

    email = claims.get("email")
    if not isinstance(email, str) or not email.strip():
        raise HTTPException(
            status_code=422,
            detail="Account email is required.",
        )
    name = claims.get("name")
    name = name.strip()[:255] if isinstance(name, str) and name.strip() else None
    return AuthenticatedUser(id=user_id, email=email.strip(), name=name)


async def get_current_user(
    authorization: str | None = Header(default=None),
) -> AuthenticatedUser:
    """FastAPI dependency: the verified user behind the bearer token."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authorization required.")
    return await run_in_threadpool(_verify_token, token.strip())
