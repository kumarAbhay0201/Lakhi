from datetime import datetime, timezone
from uuid import uuid4

import psycopg
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import waiting_list
from app.auth import AuthenticatedUser, get_current_user
from app.db import DatabaseNotConfiguredError
from app.main import app

USER = AuthenticatedUser(id=uuid4(), email="Person@Example.com", name="Test Person")


def row() -> dict:
    return {
        "id": uuid4(),
        "email": "person@example.com",
        "name": "Test Person",
        "provider": "google",
        "provider_subject": "google-subject",
        "created_at": datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc),
    }


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: USER
    yield TestClient(app)
    app.dependency_overrides.clear()


def patch_register(monkeypatch, result=None, error=None):
    def fake(user):
        assert user == USER
        if error:
            raise error
        return result

    monkeypatch.setattr(waiting_list, "_register", fake)


def test_new_registration(monkeypatch, client):
    patch_register(monkeypatch, (row(), True))
    response = client.post("/api/v1/waiting-list/google")

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["already_registered"] is False
    assert body["message"] == "Successfully joined the waiting list."
    assert body["entry"]["email"] == "person@example.com"
    assert body["entry"]["created_at"] == "2026-12-13T12:00:00+00:00"


def test_repeat_registration_is_idempotent(monkeypatch, client):
    patch_register(monkeypatch, (row(), False))
    body = client.post("/api/v1/waiting-list/google").json()

    assert body["success"] is True
    assert body["already_registered"] is True


def test_non_google_account_is_forbidden(monkeypatch, client):
    patch_register(monkeypatch, error=HTTPException(status_code=403, detail="Google authentication is required."))
    assert client.post("/api/v1/waiting-list/google").status_code == 403


def test_database_not_configured_is_503(monkeypatch, client):
    patch_register(monkeypatch, error=DatabaseNotConfiguredError("x"))
    assert client.post("/api/v1/waiting-list/google").status_code == 503


def test_database_outage_is_503(monkeypatch, client):
    patch_register(monkeypatch, error=psycopg.OperationalError("down"))
    assert client.post("/api/v1/waiting-list/google").status_code == 503


def test_email_owned_by_another_account_is_409(monkeypatch, client):
    patch_register(monkeypatch, error=psycopg.errors.UniqueViolation("dup"))
    assert client.post("/api/v1/waiting-list/google").status_code == 409
