"""Repository tests.

The database tests need a *non-production* Neon branch with
backend/migrations applied. Set TEST_DATABASE_URL to run them; otherwise they
are skipped. Each test runs inside a transaction that is always rolled back.
"""

import os
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row

from app import db, repository
from app.config import Settings

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


def test_get_pool_requires_database_url(monkeypatch):
    monkeypatch.setattr(db, "_pool", None)
    monkeypatch.setattr(db, "get_settings", lambda: Settings(database_url="", _env_file=None))
    with pytest.raises(db.DatabaseNotConfiguredError):
        db.get_pool()


@pytest.fixture
def conn():
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    with psycopg.connect(TEST_DATABASE_URL, row_factory=dict_row, prepare_threshold=None) as c:
        yield c
        c.rollback()


def test_upsert_app_user_is_idempotent_and_normalizes_email(conn):
    user_id = uuid4()
    first = repository.upsert_app_user(
        conn, user_id=user_id, email="  Ada@Example.COM ", display_name="Ada"
    )
    assert first["email"] == "ada@example.com"
    assert first["plan_code"] == "free"

    second = repository.upsert_app_user(
        conn, user_id=user_id, email="ada@example.com", display_name=None
    )
    assert second["id"] == first["id"]
    assert second["display_name"] == "Ada"  # a missing name never erases the stored one
    count = conn.execute("SELECT count(*) AS n FROM app_users WHERE id = %s", (user_id,)).fetchone()
    assert count["n"] == 1


def test_add_to_waiting_list_is_idempotent_per_email(conn):
    user_id = uuid4()
    repository.upsert_app_user(conn, user_id=user_id, email="w@example.com", display_name=None)

    row, created = repository.add_to_waiting_list(
        conn, user_id=user_id, email="W@Example.com", name="W",
        provider="google", provider_subject=str(user_id),
    )
    assert created is True
    assert row["email"] == "w@example.com"

    again, created_again = repository.add_to_waiting_list(
        conn, user_id=user_id, email="w@example.com", name="W",
        provider="google", provider_subject=str(user_id),
    )
    assert created_again is False
    assert again["id"] == row["id"]


def test_add_to_waiting_list_finds_entry_by_provider_subject(conn):
    subject = str(uuid4())
    row, _ = repository.add_to_waiting_list(
        conn, user_id=None, email="old@example.com", name=None,
        provider="google", provider_subject=subject,
    )
    # Same identity, different email: the subject index fires and we get the original.
    again, created = repository.add_to_waiting_list(
        conn, user_id=None, email="new@example.com", name=None,
        provider="google", provider_subject=subject,
    )
    assert created is False
    assert again["id"] == row["id"]


def test_get_google_account_id_reads_neon_auth_accounts(conn):
    user_id = uuid4()
    conn.execute(
        'INSERT INTO neon_auth."user" (id, name, email, "emailVerified") VALUES (%s, %s, %s, true)',
        (user_id, "G", f"{user_id}@example.com"),
    )
    assert repository.get_google_account_id(conn, user_id) is None

    conn.execute(
        'INSERT INTO neon_auth.account (id, "accountId", "providerId", "userId", "updatedAt") '
        "VALUES (gen_random_uuid(), %s, 'google', %s, now())",
        ("google-sub-123", user_id),
    )
    assert repository.get_google_account_id(conn, user_id) == "google-sub-123"
