"""Admin panel endpoints.

Authorisation tests need no database. Behaviour tests need TEST_DATABASE_URL
(a non-production Neon branch); they run inside a transaction that is rolled back.
"""

from uuid import uuid4

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import admin, repository
from app.auth import AuthenticatedUser, get_current_user
from app.main import app

ME = AuthenticatedUser(id=uuid4(), email="me-admin@example.com", name="Me")

READ_ROUTES = [
    "/api/v1/admin/overview",
    "/api/v1/admin/users",
    f"/api/v1/admin/users/{uuid4()}",
    "/api/v1/admin/jobs",
    "/api/v1/admin/activity",
    "/api/v1/admin/health",
    "/api/v1/admin/storage",
    "/api/v1/admin/waiting-list",
    "/api/v1/admin/audit",
]
WRITE_ROUTES = [
    (f"/api/v1/admin/users/{uuid4()}/access", {"status": "active"}),
    ("/api/v1/admin/users/access/bulk", {"user_ids": [str(uuid4())], "status": "active"}),
    ("/api/v1/admin/waiting-list/pre-approve", {"email": "a@example.com"}),
]


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: ME
    admin._hits.clear()
    yield TestClient(app)
    app.dependency_overrides.clear()


def as_role(monkeypatch, role):
    monkeypatch.setattr(admin, "_lookup_role", lambda user: role)


# ------------------------------------------------------------------ authorisation (no DB)


def test_every_admin_route_depends_on_require_admin():
    """A new route that forgets the guard fails this test."""

    def deps(dependant):
        for sub in dependant.dependencies:
            yield sub.call
            yield from deps(sub)

    admin_routes = [r for r in admin.router.routes if isinstance(r, APIRoute)]
    assert len(admin_routes) >= 12
    for route in admin_routes:
        assert admin.require_admin in set(deps(route.dependant)), route.path


@pytest.mark.parametrize("path", READ_ROUTES)
def test_reads_need_a_token(path):
    assert TestClient(app).get(path).status_code == 401


@pytest.mark.parametrize("path", READ_ROUTES)
def test_non_admin_cannot_tell_admin_routes_exist(client, monkeypatch, path):
    as_role(monkeypatch, None)
    response = client.get(path)
    assert response.status_code == 404
    assert response.json() == client.get("/api/v1/admin/nope").json()


@pytest.mark.parametrize("path,body", WRITE_ROUTES)
def test_writes_need_a_token(path, body):
    assert TestClient(app).post(path, json=body).status_code == 401


@pytest.mark.parametrize("role", [None, "admin"])
@pytest.mark.parametrize("path,body", WRITE_ROUTES)
def test_only_a_super_admin_can_write(client, monkeypatch, role, path, body):
    as_role(monkeypatch, role)
    assert client.post(path, json=body).status_code == 404


def test_audit_log_is_super_admin_only(client, monkeypatch):
    as_role(monkeypatch, "admin")
    assert client.get("/api/v1/admin/audit").status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/admin/users?page_size=101",
        "/api/v1/admin/users?page=0",
        "/api/v1/admin/users?sort=password",
        "/api/v1/admin/users?plan=gold",
        "/api/v1/admin/users?access=root",
        "/api/v1/admin/jobs?status=drop",
        "/api/v1/admin/jobs?user=not-a-uuid",
        "/api/v1/admin/waiting-list?status=x",
        "/api/v1/admin/activity?limit=1000",
    ],
)
def test_filters_are_allow_listed_and_pages_are_capped(client, monkeypatch, path):
    as_role(monkeypatch, "super_admin")
    assert client.get(path).status_code == 422


@pytest.mark.parametrize(
    "path,body",
    [
        (f"/api/v1/admin/users/{uuid4()}/access", {"status": "root"}),
        (f"/api/v1/admin/users/{uuid4()}/access", {}),
        ("/api/v1/admin/users/access/bulk", {"user_ids": [], "status": "active"}),
        ("/api/v1/admin/users/access/bulk", {"user_ids": [str(uuid4())] * 2, "status": "active"}),
        (
            "/api/v1/admin/users/access/bulk",
            {"user_ids": [str(uuid4()) for _ in range(51)], "status": "active"},
        ),
        ("/api/v1/admin/waiting-list/pre-approve", {"email": "not-an-email"}),
        ("/api/v1/admin/waiting-list/pre-approve", {"email": "a b@example.com"}),
    ],
)
def test_bad_write_bodies_are_rejected(client, monkeypatch, path, body):
    as_role(monkeypatch, "super_admin")
    assert client.post(path, json=body).status_code == 422


def test_admin_requests_are_rate_limited(client, monkeypatch):
    as_role(monkeypatch, "admin")
    monkeypatch.setattr(admin, "READ_LIMIT_PER_MINUTE", 3)
    codes = [client.get("/api/v1/admin/me").status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_responses_are_never_cacheable(client, monkeypatch):
    as_role(monkeypatch, "admin")
    assert client.get("/api/v1/admin/me").headers["cache-control"] == "no-store"


# ------------------------------------------------------------------ behaviour (database)

FORBIDDEN = ("object_key", "bucket_name", "options", "token", "secret", "signed", "url")


def walk_keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from walk_keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from walk_keys(v)


def make_user(conn, *, email=None, access="waitlist", plan="free", google=True, verified=True):
    uid = uuid4()
    email = email or f"{uid}@example.com"
    conn.execute(
        'INSERT INTO neon_auth."user" (id, name, email, "emailVerified") VALUES (%s, %s, %s, %s)',
        (uid, "T", email, verified),
    )
    conn.execute(
        'INSERT INTO neon_auth.account (id, "accountId", "providerId", "userId", "updatedAt") '
        "VALUES (gen_random_uuid(), %s, %s, %s, now())",
        (str(uid), "google" if google else "credential", uid),
    )
    repository.upsert_app_user(conn, user_id=uid, email=email, display_name=None)
    conn.execute(
        "UPDATE app_users SET access_status = %s, plan_code = %s WHERE id = %s", (access, plan, uid)
    )
    return uid


def make_admin(conn, role="super_admin"):
    uid = make_user(conn, access="active")
    conn.execute("INSERT INTO app_admins (user_id, role) VALUES (%s, %s)", (uid, role))
    return uid


@pytest.fixture
def me(use_conn):
    """The signed-in test user, registered as a super admin inside the rolled-back transaction."""
    uid = make_admin(use_conn)
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        id=uid, email="x@example.com", name=None
    )
    admin._hits.clear()
    yield uid
    app.dependency_overrides.clear()


def add_jobs(conn, uid, statuses):
    for st in statuses:
        job = repository.insert_job(
            conn, job_id=uuid4(), user_id=uid, feature_code="auto_caption", options={"k": "secret"}
        )
        conn.execute("UPDATE edit_jobs SET status=%s, finished_at=now() WHERE id=%s", (st, job["id"]))


def test_users_list_quota_matches_the_job_api_rule(use_conn, me):
    uid = make_user(use_conn, access="active")
    add_jobs(use_conn, uid, ["succeeded", "succeeded", "queued", "failed", "cancelled"])
    client = TestClient(app)
    body = client.get("/api/v1/admin/users", params={"q": str(uid)}).json()
    row = body["items"][0]
    assert row["quota"]["auto_caption"] == {"used": 3, "limit": 5, "remaining": 2}
    # the same number the job API would enforce
    from app.jobs import _period_start

    assert 3 == repository.count_quota_used(
        use_conn, uid, "auto_caption", period_start=_period_start(), window_seconds=1800
    )
    assert row["can_activate"] is True and row["providers"] == ["google"]


def test_users_list_filters_sorts_and_search_is_literal(use_conn, me):
    a = make_user(use_conn, email="alpha-test@example.com", plan="pro", access="active")
    make_user(use_conn, email="beta-test@example.com", access="suspended")
    client = TestClient(app)
    hits = client.get("/api/v1/admin/users", params={"plan": "pro", "q": "alpha-test"}).json()
    assert [r["id"] for r in hits["items"]] == [str(a)]
    assert client.get("/api/v1/admin/users", params={"q": "%"}).json()["total"] == 0  # not a wildcard
    sus = client.get("/api/v1/admin/users", params={"access": "suspended", "q": "beta-test"}).json()
    assert sus["total"] == 1
    for sort in ("joined", "email", "used", "last_job", "last_sign_in"):
        assert client.get("/api/v1/admin/users", params={"sort": sort}).status_code == 200


def test_user_detail_writes_an_audit_row_and_hides_storage_details(use_conn, me):
    uid = make_user(use_conn, access="active")
    add_jobs(use_conn, uid, ["succeeded"])
    response = TestClient(app).get(f"/api/v1/admin/users/{uid}")
    assert response.status_code == 200
    assert not [k for k in walk_keys(response.json()) if k.lower() in FORBIDDEN]
    logged = use_conn.execute(
        "SELECT admin_id, target_user_id FROM admin_audit_log WHERE action='view_user' "
        "AND target_user_id=%s",
        (uid,),
    ).fetchall()
    assert logged == [{"admin_id": me, "target_user_id": uid}]
    assert TestClient(app).get(f"/api/v1/admin/users/{uuid4()}").status_code == 404


def test_lists_never_expose_job_options_or_storage_keys(use_conn, me):
    uid = make_user(use_conn, access="active")
    add_jobs(use_conn, uid, ["succeeded", "failed"])
    client = TestClient(app)
    for path in ("jobs", "activity", "overview", "health", "waiting-list", "audit"):
        body = client.get(f"/api/v1/admin/{path}").json()
        assert not [k for k in walk_keys(body) if k.lower() in FORBIDDEN], path
    jobs = client.get("/api/v1/admin/jobs", params={"user": str(uid), "status": "failed"}).json()
    assert jobs["total"] == 1 and jobs["items"][0]["user_email"].endswith("@example.com")


def test_overview_health_and_activity_run(use_conn, me):
    uid = make_user(use_conn, access="active")
    add_jobs(use_conn, uid, ["succeeded", "queued"])
    client = TestClient(app)
    overview = client.get("/api/v1/admin/overview").json()
    assert len(overview["jobs_per_day"]) == 14
    assert overview["quota_limits"]["free"] == 5
    health = client.get("/api/v1/admin/health").json()
    assert health["queued"] >= 1
    feed = client.get("/api/v1/admin/activity", params={"limit": 5}).json()
    assert len(feed["items"]) == 5 and feed["next_before"]
    older = client.get("/api/v1/admin/activity", params={"before": feed["next_before"]}).json()
    assert all(i["at"] < feed["next_before"] for i in older["items"])


def test_approve_activates_audits_and_is_idempotent(use_conn, me):
    uid = make_user(use_conn)
    client = TestClient(app)
    first = client.post(f"/api/v1/admin/users/{uid}/access", json={"status": "active"})
    assert first.status_code == 200, first.text
    assert first.json()["results"][0] == {
        "user_id": str(uid), "from": "waitlist", "to": "active", "changed": True,
    }
    row = use_conn.execute(
        "SELECT access_status, access_changed_by FROM app_users WHERE id=%s", (uid,)
    ).fetchone()
    assert row == {"access_status": "active", "access_changed_by": me}

    again = client.post(f"/api/v1/admin/users/{uid}/access", json={"status": "active"})
    assert again.json()["changed"] == 0
    audits = use_conn.execute(
        "SELECT details FROM admin_audit_log WHERE action='access_change' AND target_user_id=%s", (uid,)
    ).fetchall()
    assert audits == [{"details": {"from": "waitlist", "to": "active"}}]  # the no-op wrote nothing


@pytest.mark.parametrize("kwargs", [{"google": False}, {"verified": False}])
def test_only_verified_google_accounts_can_be_approved(use_conn, me, kwargs):
    uid = make_user(use_conn, **kwargs)
    response = TestClient(app).post(f"/api/v1/admin/users/{uid}/access", json={"status": "active"})
    assert response.status_code == 409
    assert repository.get_access_status(use_conn, uid) == "waitlist"


def test_banned_accounts_cannot_be_approved(use_conn, me):
    uid = make_user(use_conn)
    use_conn.execute('UPDATE neon_auth."user" SET banned = true WHERE id = %s', (uid,))
    assert TestClient(app).post(
        f"/api/v1/admin/users/{uid}/access", json={"status": "active"}
    ).status_code == 409


def test_unknown_user_is_404(use_conn, me):
    assert TestClient(app).post(
        f"/api/v1/admin/users/{uuid4()}/access", json={"status": "active"}
    ).status_code == 404


def test_you_cannot_suspend_yourself_or_the_last_super_admin(use_conn, me):
    client = TestClient(app)
    assert client.post(f"/api/v1/admin/users/{me}/access", json={"status": "suspended"}).status_code == 409
    other = make_admin(use_conn)  # a second super admin may suspend... but not the last active one
    use_conn.execute("UPDATE app_users SET access_status='suspended' WHERE id=%s", (other,))
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id=other, email="o@example.com", name=None)
    # `other` is suspended but still a super admin row; suspending `me` would leave no active super admin
    result = client.post(f"/api/v1/admin/users/{me}/access", json={"status": "suspended"})
    assert result.status_code == 409
    assert repository.get_access_status(use_conn, me) == "active"


def test_bulk_is_all_or_nothing(use_conn, me):
    good = make_user(use_conn)
    bad = make_user(use_conn, google=False)  # cannot be approved
    response = TestClient(app).post(
        "/api/v1/admin/users/access/bulk", json={"user_ids": [str(good), str(bad)], "status": "active"}
    )
    assert response.status_code == 409
    # the route's transaction is the test transaction here, so assert the rule rather than the rollback
    ok = TestClient(app).post(
        "/api/v1/admin/users/access/bulk", json={"user_ids": [str(good)], "status": "active"}
    )
    assert ok.status_code == 200 and ok.json()["changed"] == 1


def test_pre_approve_new_email_creates_an_approved_entry(use_conn, me):
    response = TestClient(app).post(
        "/api/v1/admin/waiting-list/pre-approve", json={"email": "  Friend@Example.COM "}
    )
    assert response.status_code == 200
    assert response.json()["activated"] is False and response.json()["reason"] == "not_signed_in"
    row = use_conn.execute(
        "SELECT approved_by FROM waiting_list WHERE lower(email)='friend@example.com'"
    ).fetchone()
    assert row == {"approved_by": me}
    # saying it twice changes nothing
    again = TestClient(app).post(
        "/api/v1/admin/waiting-list/pre-approve", json={"email": "friend@example.com"}
    )
    assert again.status_code == 200
    assert use_conn.execute(
        "SELECT count(*) AS n FROM waiting_list WHERE lower(email)='friend@example.com'"
    ).fetchone()["n"] == 1


def test_pre_approve_activates_an_existing_verified_google_account(use_conn, me):
    uid = make_user(use_conn, email="existing@example.com")
    result = TestClient(app).post(
        "/api/v1/admin/waiting-list/pre-approve", json={"email": "existing@example.com"}
    ).json()
    assert result["activated"] is True
    assert repository.get_access_status(use_conn, uid) == "active"


def test_pre_approve_does_not_activate_a_password_account(use_conn, me):
    uid = make_user(use_conn, email="password-only@example.com", google=False)
    result = TestClient(app).post(
        "/api/v1/admin/waiting-list/pre-approve", json={"email": "password-only@example.com"}
    ).json()
    assert result["activated"] is False and result["reason"] == "not_verified_google"
    assert repository.get_access_status(use_conn, uid) == "waitlist"


def test_waiting_list_view_and_filters(use_conn, me):
    uid = make_user(use_conn, email="listed@example.com")
    use_conn.execute("INSERT INTO waiting_list (user_id, email) VALUES (%s, %s)", (uid, "listed@example.com"))
    client = TestClient(app)
    pending = client.get("/api/v1/admin/waiting-list", params={"status": "pending", "q": "listed@"}).json()
    assert pending["total"] == 1
    item = pending["items"][0]
    assert item["access_status"] == "waitlist" and item["can_activate"] is True
    client.post(f"/api/v1/admin/users/{uid}/access", json={"status": "active"})
    active = client.get("/api/v1/admin/waiting-list", params={"status": "active", "q": "listed@"}).json()
    assert active["total"] == 1 and active["items"][0]["approved_at"]


def test_audit_log_lists_actions_for_super_admin(use_conn, me):
    uid = make_user(use_conn)
    TestClient(app).post(f"/api/v1/admin/users/{uid}/access", json={"status": "active"})
    audit = TestClient(app).get("/api/v1/admin/audit").json()
    assert any(i["action"] == "access_change" and i["target_email"].endswith("@example.com") for i in audit["items"])


# ---------------------------------------------------------------------------- storage monitor


@pytest.fixture
def clean_measure(monkeypatch):
    admin._measured.update(at=0.0, data=None)
    yield
    admin._measured.update(at=0.0, data=None)


def test_storage_level_thresholds():
    assert admin._storage_level(None) == "unknown"
    assert admin._storage_level(0.5) == "ok"
    assert admin._storage_level(0.8) == "warn"
    assert admin._storage_level(0.95) == "critical"


def test_measurement_is_cached_and_forced_refresh_is_throttled(monkeypatch, clean_measure):
    calls = []

    def fake_usage(*, max_objects):
        calls.append(max_objects)
        return {"total_bytes": 10, "objects": 1, "staging_bytes": 0, "users_bytes": 10, "truncated": False}

    monkeypatch.setattr(admin.storage, "bucket_usage", fake_usage)
    first, problem = admin._measure_bucket(False)
    assert first["total_bytes"] == 10 and problem is None
    admin._measure_bucket(False)
    admin._measure_bucket(True)  # forced, but under 30 s since the last listing: still cached
    assert len(calls) == 1
    admin._measured["at"] -= admin.MIN_REFRESH_SECONDS + 1
    admin._measure_bucket(True)
    assert len(calls) == 2


def test_failed_measurement_serves_the_last_good_value(monkeypatch, clean_measure):
    good = {"total_bytes": 7, "objects": 1, "staging_bytes": 0, "users_bytes": 7, "truncated": False}
    admin._measured.update(at=-10_000.0, data=good)  # long expired

    def boom(*, max_objects):
        raise admin.storage.StorageError("down")

    monkeypatch.setattr(admin.storage, "bucket_usage", boom)
    data, problem = admin._measure_bucket(False)
    assert data == good and problem == "unavailable"


def test_unconfigured_storage_is_reported_not_an_error(monkeypatch, clean_measure):
    def missing(*, max_objects):
        raise admin.storage.StorageNotConfiguredError("x")

    monkeypatch.setattr(admin.storage, "bucket_usage", missing)
    assert admin._measure_bucket(False) == (None, "not_configured")


def test_bucket_usage_sums_sizes_by_prefix(monkeypatch):
    from app import storage

    class Pager:
        def paginate(self, **kw):
            yield {"Contents": [
                {"Key": "staging/u/j/clip-1.mp4", "Size": 100},
                {"Key": "users/u/videos/v.mp4", "Size": 40},
                {"Key": "users/u/base/v.mp4", "Size": 30},
                {"Key": "other/x", "Size": 5},
            ]}

    class Client:
        def get_paginator(self, name):
            return Pager()

    monkeypatch.setattr(storage, "get_client", lambda: Client())
    monkeypatch.setattr(storage, "get_bucket", lambda: "b")
    assert storage.bucket_usage(max_objects=10) == {
        "total_bytes": 175, "objects": 4, "staging_bytes": 100, "users_bytes": 70,
        "base_bytes": 30, "exports_bytes": 40, "truncated": False,
    }
    assert storage.bucket_usage(max_objects=2)["truncated"] is True


def test_storage_endpoint_reports_capacity_and_remaining(use_conn, me, monkeypatch, clean_measure):
    monkeypatch.setattr(
        admin.storage, "bucket_usage",
        lambda *, max_objects: {"total_bytes": 4 * 1024**3, "objects": 9, "staging_bytes": 0,
                                "users_bytes": 4 * 1024**3, "truncated": False},
    )
    body = TestClient(app).get("/api/v1/admin/storage").json()
    assert body["capacity_bytes"] == 10 * 1024**3
    assert body["used_source"] == "measured" and body["level"] == "warn"
    assert body["remaining_bytes"] == 1024**3
    assert not [k for k in walk_keys(body) if k.lower() in FORBIDDEN]
