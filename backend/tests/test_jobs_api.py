"""Job API tests. Validation/auth tests need no database; the rest need TEST_DATABASE_URL."""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app import repository
from app.auth import AuthenticatedUser, get_current_user
from app.main import app

MB = 1024 * 1024
USER = AuthenticatedUser(id=uuid4(), email="job-tester@example.com", name="Job Tester")
OTHER = AuthenticatedUser(id=uuid4(), email="someone-else@example.com", name=None)


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: USER
    yield TestClient(app)
    app.dependency_overrides.clear()


def body(**overrides):
    payload = {
        "language": "en",
        "clips": [{"filename": "1.mp4", "size_bytes": 10 * MB}],
    }
    payload.update(overrides)
    return payload


# ----------------------------------------------------- rejected before any DB or storage work


def test_requires_authentication():
    plain = TestClient(app)
    assert plain.post("/api/v1/jobs", json=body()).status_code == 401
    assert plain.get(f"/api/v1/jobs/{uuid4()}").status_code == 401
    assert plain.get("/api/v1/videos").status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        body(language="ja"),
        body(project_name="x" * 61),
        body(feature_code="engaging_content"),
        body(clips=[{"filename": "intro.mp4", "size_bytes": MB}]),
        body(clips=[{"filename": "1.exe", "size_bytes": MB}]),
        body(clips=[{"filename": "1.mp4", "size_bytes": 600 * MB}]),
        body(clips=[{"filename": f"{i}.mp4", "size_bytes": MB} for i in range(1, 12)]),
        body(clips=[]),
    ],
)
def test_bad_requests_are_rejected_without_touching_the_database(client, payload):
    # No database is configured in this test: reaching it would answer 503, not 422.
    assert client.post("/api/v1/jobs", json=payload).status_code == 422


# ------------------------------------------------------------------ with a database


def create(client, **overrides):
    return client.post("/api/v1/jobs", json=body(**overrides))


def test_the_project_name_is_cleaned_and_stored(client, use_conn, fake_storage):
    response = create(client, project_name="  My   launch\tvideo\x00  ")
    assert response.status_code == 201, response.text
    job = repository.get_job(use_conn, UUID(response.json()["job_id"]), USER.id)
    assert job["options"]["project_name"] == "My launch video"
    assert repository.get_job(use_conn, UUID(create(client).json()["job_id"]), USER.id)["options"]["project_name"] is None


def test_create_returns_presigned_uploads_and_a_server_chosen_key(client, use_conn, fake_storage):
    response = create(
        client,
        clips=[{"filename": "2.mov", "size_bytes": MB}, {"filename": "1.mp4", "size_bytes": MB}],
        inspiration={"filename": "ref.mp4", "size_bytes": MB},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert [u["kind"] for u in data["uploads"]] == ["clip", "clip", "inspiration"]
    assert data["uploads"][0]["clip_number"] == 1
    assert data["uploads"][0]["headers"] == {"Content-Type": "video/mp4"}
    assert f"staging/{USER.id}/{data['job_id']}/clip-1.mp4" in data["uploads"][0]["url"]

    job = repository.get_job(use_conn, UUID(data["job_id"]), USER.id)
    assert job["status"] == "awaiting_upload"
    assert job["options"]["output"] == {"width": 1080, "height": 1920, "fps": 30}


def test_open_job_limit_stops_a_third_job(client, use_conn, fake_storage):
    assert create(client).status_code == 201
    assert create(client).status_code == 201
    assert create(client).status_code == 429


def test_free_plan_quota_counts_finished_and_in_flight_jobs(client, use_conn, fake_storage):
    repository.upsert_app_user(use_conn, user_id=USER.id, email=USER.email, display_name=None)
    for _ in range(4):  # four succeeded this month
        job = repository.insert_job(
            use_conn, job_id=uuid4(), user_id=USER.id, feature_code="auto_caption", options={}
        )
        use_conn.execute(
            "UPDATE edit_jobs SET status='succeeded', finished_at=now() WHERE id=%s", (job["id"],)
        )
    assert create(client).status_code == 201  # fifth: allowed, now in flight
    assert create(client).status_code == 403  # sixth would exceed 5/month


def test_failed_and_cancelled_jobs_do_not_use_quota(client, use_conn, fake_storage):
    repository.upsert_app_user(use_conn, user_id=USER.id, email=USER.email, display_name=None)
    for state in ("failed", "cancelled") * 3:
        job = repository.insert_job(
            use_conn, job_id=uuid4(), user_id=USER.id, feature_code="auto_caption", options={}
        )
        use_conn.execute("UPDATE edit_jobs SET status=%s, finished_at=now() WHERE id=%s", (state, job["id"]))
    assert create(client).status_code == 201


def start(client, job_id):
    return client.post(f"/api/v1/jobs/{job_id}/start")


def test_start_requires_every_upload_with_the_declared_size(client, use_conn, fake_storage):
    data = create(client).json()
    key = f"staging/{USER.id}/{data['job_id']}/clip-1.mp4"

    assert start(client, data["job_id"]).status_code == 409  # nothing uploaded yet

    fake_storage.put(key, 5 * MB, "video/mp4")  # wrong size
    assert start(client, data["job_id"]).status_code == 422
    assert key in fake_storage.deleted  # the mismatched object is not kept

    fake_storage.put(key, 10 * MB, "video/mp4")
    response = start(client, data["job_id"])
    assert response.status_code == 200
    assert response.json()["status"] == "queued"
    assert start(client, data["job_id"]).json()["status"] == "queued"  # idempotent

    inputs = use_conn.execute(
        "SELECT clip_number, size_bytes, bucket_name FROM edit_job_inputs WHERE edit_job_id=%s",
        (data["job_id"],),
    ).fetchall()
    assert inputs == [{"clip_number": 1, "size_bytes": 10 * MB, "bucket_name": "test-bucket"}]


def test_start_rejects_a_wrong_content_type(client, use_conn, fake_storage):
    data = create(client).json()
    fake_storage.put(f"staging/{USER.id}/{data['job_id']}/clip-1.mp4", 10 * MB, "application/x-msdownload")
    assert start(client, data["job_id"]).status_code == 422


def test_other_users_jobs_look_missing(client, use_conn, fake_storage):
    data = create(client).json()
    app.dependency_overrides[get_current_user] = lambda: OTHER
    for call in (
        lambda: client.get(f"/api/v1/jobs/{data['job_id']}"),
        lambda: start(client, data["job_id"]),
        lambda: client.post(f"/api/v1/jobs/{data['job_id']}/cancel"),
    ):
        assert call().status_code == 404


def test_cancel_frees_staging_files_and_the_slot(client, use_conn, fake_storage):
    data = create(client).json()
    key = f"staging/{USER.id}/{data['job_id']}/clip-1.mp4"
    fake_storage.put(key, 10 * MB, "video/mp4")

    response = client.post(f"/api/v1/jobs/{data['job_id']}/cancel")
    assert response.json()["status"] == "cancelled"
    assert key in fake_storage.deleted
    assert client.post(f"/api/v1/jobs/{data['job_id']}/cancel").json()["status"] == "cancelled"
    assert start(client, data["job_id"]).status_code == 409


def test_expired_upload_window_cannot_be_started(client, use_conn, fake_storage):
    data = create(client).json()
    use_conn.execute(
        "UPDATE edit_jobs SET created_at = now() - interval '2 hours' WHERE id=%s", (data["job_id"],)
    )
    assert start(client, data["job_id"]).status_code == 410


def test_video_list_and_download_are_scoped_to_the_owner(client, use_conn, fake_storage):
    repository.upsert_app_user(use_conn, user_id=USER.id, email=USER.email, display_name=None)
    job = repository.insert_job(
        use_conn, job_id=uuid4(), user_id=USER.id, feature_code="auto_caption", options={}
    )
    use_conn.execute("UPDATE edit_jobs SET status='processing', worker_id='w' WHERE id=%s", (job["id"],))
    video_id = uuid4()
    repository.finalize_job(
        use_conn, job_id=job["id"], user_id=USER.id, video_id=video_id, bucket_name="test-bucket",
        object_key=f"users/{USER.id}/videos/{video_id}.mp4", filename="out.mp4",
        size_bytes=MB, duration_ms=1000, width=1080, height=1920,
    )
    assert [v["id"] for v in client.get("/api/v1/videos").json()["videos"]] == [str(video_id)]
    assert client.get(f"/api/v1/videos/{video_id}/download").status_code == 200

    app.dependency_overrides[get_current_user] = lambda: OTHER
    assert client.get("/api/v1/videos").json()["videos"] == []
    assert client.get(f"/api/v1/videos/{video_id}/download").status_code == 404
