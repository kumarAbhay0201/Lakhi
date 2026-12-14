from uuid import uuid4

from fastapi.testclient import TestClient

from app import me, repository
from app.auth import AuthenticatedUser, get_current_user
from app.main import app

USER = AuthenticatedUser(id=uuid4(), email="me-tester@example.com", name="Me Tester")


def client():
    app.dependency_overrides[get_current_user] = lambda: USER
    return TestClient(app)


def test_me_and_job_list_need_a_token():
    plain = TestClient(app)
    assert plain.get("/api/v1/me").status_code == 401
    assert plain.get("/api/v1/jobs").status_code == 401


def test_me_is_not_cacheable_and_passes_the_summary_through(monkeypatch):
    monkeypatch.setattr(me, "_load", lambda user: {"access_status": "active"})
    try:
        response = client().get("/api/v1/me")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200 and response.json() == {"access_status": "active"}
    assert response.headers["cache-control"] == "no-store"


def test_job_list_limit_is_bounded():
    try:
        assert client().get("/api/v1/jobs?limit=21").status_code == 422
        assert client().get("/api/v1/jobs?limit=0").status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_unregistered_user_is_a_waitlist_member_with_no_quota_used(use_conn):
    summary = me._load(USER)
    assert summary["access_status"] == "waitlist"
    assert summary["quota"]["auto_caption"] == {"used": 0, "limit": 5, "remaining": 5}


def test_quota_matches_what_job_creation_enforces(use_conn):
    repository.upsert_app_user(use_conn, user_id=USER.id, email=USER.email, display_name=None)
    for status in ("succeeded", "queued", "failed"):
        job = repository.insert_job(
            use_conn, job_id=uuid4(), user_id=USER.id, feature_code="auto_caption", options={"k": "v"}
        )
        use_conn.execute("UPDATE edit_jobs SET status=%s, finished_at=now() WHERE id=%s", (status, job["id"]))
    summary = me._load(USER)
    assert summary["quota"]["auto_caption"] == {"used": 2, "limit": 5, "remaining": 3}
    assert summary["open_jobs"] == 1 and summary["admin_role"] is None
    jobs = repository.list_jobs_for_user(use_conn, USER.id, limit=5)
    assert len(jobs) == 3 and "options" not in jobs[0]
