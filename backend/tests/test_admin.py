"""Admin authorisation and the access gate. DB tests need TEST_DATABASE_URL (rolled back)."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import admin, repository
from app.auth import AuthenticatedUser, get_current_user
from app.main import app

MB = 1024 * 1024
USER = AuthenticatedUser(id=uuid4(), email="admin-tester@example.com", name="Admin Tester")


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: USER
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_admin_routes_require_a_token():
    assert TestClient(app).get("/api/v1/admin/me").status_code == 401


def test_non_admin_gets_the_same_404_as_an_unknown_route(client, monkeypatch):
    monkeypatch.setattr(admin, "_lookup_role", lambda user: None)
    hidden = client.get("/api/v1/admin/me")
    unknown = client.get("/api/v1/admin/does-not-exist")
    assert hidden.status_code == 404
    assert hidden.json() == unknown.json()


def test_admin_gets_role_and_no_store(client, monkeypatch):
    monkeypatch.setattr(admin, "_lookup_role", lambda user: "super_admin")
    response = client.get("/api/v1/admin/me")
    assert response.status_code == 200
    assert response.json() == {"role": "super_admin"}
    assert response.headers["cache-control"] == "no-store"


def test_revoke_takes_effect_on_the_next_request(client, monkeypatch):
    roles = iter(["admin", None])
    monkeypatch.setattr(admin, "_lookup_role", lambda user: next(roles))
    assert client.get("/api/v1/admin/me").status_code == 200
    assert client.get("/api/v1/admin/me").status_code == 404


@pytest.mark.parametrize("access", ["waitlist", "suspended"])
def test_gate_rejects_unapproved_users(access):
    from fastapi import HTTPException

    from app.jobs import _require_active

    with pytest.raises(HTTPException) as err:
        _require_active(access)
    assert err.value.status_code == 403
    _require_active("active")  # approved users pass


# ------------------------------------------------------------------ with a database


def set_access(conn, user_id, access):
    conn.execute("UPDATE app_users SET access_status = %s WHERE id = %s", (access, user_id))


def test_new_user_starts_on_the_waitlist_and_relogin_never_changes_access(db_conn):
    uid = uuid4()
    row = repository.upsert_app_user(db_conn, user_id=uid, email="New@Example.com", display_name=None)
    assert row["access_status"] == "waitlist"
    set_access(db_conn, uid, "active")
    again = repository.upsert_app_user(db_conn, user_id=uid, email="new@example.com", display_name="N")
    assert again["access_status"] == "active"


def test_approved_email_without_a_verified_google_account_stays_waitlist(db_conn):
    uid = uuid4()
    db_conn.execute(
        "INSERT INTO waiting_list (email, approved_at) VALUES (%s, now())", ("friend@example.com",)
    )
    row = repository.upsert_app_user(db_conn, user_id=uid, email="friend@example.com", display_name=None)
    assert row["access_status"] == "waitlist"  # no Neon Auth user behind this id


def test_create_job_is_blocked_until_active(client, use_conn, fake_storage):
    payload = {"language": "en", "clips": [{"filename": "1.mp4", "size_bytes": MB}]}
    blocked = client.post("/api/v1/jobs", json=payload)
    assert blocked.status_code == 403
    assert blocked.json()["detail"] == "You are on the waiting list."
    set_access(use_conn, USER.id, "active")
    assert client.post("/api/v1/jobs", json=payload).status_code == 201


def test_admin_lookup_and_revoke(db_conn):
    uid = uuid4()
    repository.upsert_app_user(db_conn, user_id=uid, email="a@example.com", display_name=None)
    other = uuid4()
    repository.upsert_app_user(db_conn, user_id=other, email="b@example.com", display_name=None)
    db_conn.execute("INSERT INTO app_admins (user_id, role) VALUES (%s, 'super_admin')", (uid,))
    db_conn.execute("INSERT INTO app_admins (user_id, role) VALUES (%s, 'admin')", (other,))
    assert repository.get_admin_role(db_conn, uid) == "super_admin"
    db_conn.execute("UPDATE app_admins SET revoked_at = now() WHERE user_id = %s", (other,))
    assert repository.get_admin_role(db_conn, other) is None


def test_last_super_admin_cannot_be_removed_and_audit_is_append_only(db_conn):
    import psycopg

    uid = uuid4()
    repository.upsert_app_user(db_conn, user_id=uid, email="solo@example.com", display_name=None)
    if db_conn.execute("SELECT 1 FROM app_admins WHERE revoked_at IS NULL AND role = 'super_admin'").fetchone():
        pytest.skip("this branch already has a super admin; the trigger test needs an empty one")
    db_conn.execute("INSERT INTO app_admins (user_id, role) VALUES (%s, 'super_admin')", (uid,))
    with pytest.raises(psycopg.errors.RaiseException), db_conn.transaction():
        db_conn.execute("UPDATE app_admins SET revoked_at = now() WHERE user_id = %s", (uid,))
    repository.log_admin_action(db_conn, admin_id=uid, action="test", details={"k": 1})
    with pytest.raises(psycopg.errors.RaiseException), db_conn.transaction():
        db_conn.execute("DELETE FROM admin_audit_log WHERE admin_id = %s", (uid,))
