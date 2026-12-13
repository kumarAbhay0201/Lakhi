"""Parameterized SQL for the Neon schema (backend/migrations).

Every function takes an open connection so callers control the transaction.
All values are passed as query parameters; never build SQL with string
formatting.
"""

from typing import Any
from uuid import UUID

import psycopg

Row = dict[str, Any]


def upsert_app_user(
    conn: psycopg.Connection,
    *,
    user_id: UUID,
    email: str,
    display_name: str | None,
) -> Row:
    """Create the profile for an authenticated user, or refresh its email/name."""
    row = conn.execute(
        """
        INSERT INTO app_users (id, email, display_name)
        VALUES (%s, %s, %s)
        ON CONFLICT (id) DO UPDATE
            SET email = EXCLUDED.email,
                display_name = COALESCE(EXCLUDED.display_name, app_users.display_name)
        RETURNING *
        """,
        (user_id, email.strip().lower(), display_name),
    ).fetchone()
    assert row is not None
    return row


def get_google_account_id(conn: psycopg.Connection, user_id: UUID) -> str | None:
    """The user's Google subject from Neon Auth, or None if they did not sign in with Google."""
    row = conn.execute(
        'SELECT "accountId" FROM neon_auth.account WHERE "userId" = %s AND "providerId" = %s',
        (user_id, "google"),
    ).fetchone()
    return row["accountId"] if row else None


def add_to_waiting_list(
    conn: psycopg.Connection,
    *,
    user_id: UUID | None,
    email: str,
    name: str | None,
    provider: str,
    provider_subject: str | None,
) -> tuple[Row, bool]:
    """Idempotently register an email. Returns (row, created)."""
    email = email.strip().lower()
    inserted = conn.execute(
        """
        INSERT INTO waiting_list (user_id, email, name, provider, provider_subject)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT DO NOTHING
        RETURNING *
        """,
        (user_id, email, name, provider, provider_subject),
    ).fetchone()
    if inserted is not None:
        return inserted, True

    # A unique index fired: find the existing entry by email, then by identity.
    existing = conn.execute(
        "SELECT * FROM waiting_list WHERE lower(email) = %s",
        (email,),
    ).fetchone()
    if existing is None and provider_subject is not None:
        existing = conn.execute(
            "SELECT * FROM waiting_list WHERE provider = %s AND provider_subject = %s",
            (provider, provider_subject),
        ).fetchone()
    if existing is None:
        raise RuntimeError("Waiting-list insert conflicted but no existing row was found.")
    return existing, False
