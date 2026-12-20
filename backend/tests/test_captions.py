"""Review-room captions. Validation and auth need no database; the rest need TEST_DATABASE_URL."""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app import repository
from app.auth import AuthenticatedUser, get_current_user
from app.main import app

USER = AuthenticatedUser(id=uuid4(), email="caption-tester@example.com", name=None)
OTHER = AuthenticatedUser(id=uuid4(), email="not-the-owner@example.com", name=None)
LINES = [{"id": 1, "words": [{"text": "Hello", "start": 0.0, "end": 0.4}, {"text": "world.", "start": 0.4, "end": 0.9}]}]
LOOK = {"style": "clean", "size": "m", "position": "bottom"}


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: USER
    yield TestClient(app)
    app.dependency_overrides.clear()


def body(**overrides):
    payload = {"lines": LINES, "look": LOOK, "revision": 1}
    payload.update(overrides)
    return payload


def test_requires_authentication():
    plain = TestClient(app)
    assert plain.get(f"/api/v1/videos/{uuid4()}/captions").status_code == 401
    assert plain.put(f"/api/v1/videos/{uuid4()}/captions", json=body()).status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        body(lines=[]),
        body(look={**LOOK, "style": "comic-sans"}),
        body(look={**LOOK, "size": "xl"}),
        body(look={**LOOK, "position": "left"}),
        body(revision=0),
        body(lines=[{"id": 1, "words": []}]),
        body(lines=[{"id": 1, "words": [{"text": "", "start": 0, "end": 1}]}]),
        body(lines=[{"id": 1, "words": [{"text": "x" * 41, "start": 0, "end": 1}]}]),
        body(lines=[{"id": 1, "words": [{"text": "late", "start": 2, "end": 1}]}]),
        body(lines=[{"id": 1, "words": [{"text": "neg", "start": -1, "end": 1}]}]),
        body(lines=[{"id": i, "words": LINES[0]["words"]} for i in range(601)]),
    ],
)
def test_bad_captions_are_rejected_before_the_database(client, payload):
    # No database is configured here: reaching it would answer 503, not 422.
    assert client.put(f"/api/v1/videos/{uuid4()}/captions", json=payload).status_code == 422


# ------------------------------------------------------------------ with a database


def make_video(conn, user_id=USER.id):
    repository.upsert_app_user(conn, user_id=user_id, email=f"{user_id}@example.com", display_name=None)
    job = repository.insert_job(conn, job_id=uuid4(), user_id=user_id, feature_code="auto_caption", options={})
    conn.execute("UPDATE edit_jobs SET status='processing', worker_id='w' WHERE id=%s", (job["id"],))
    video_id = uuid4()
    repository.finalize_prepare(
        conn, job_id=job["id"], user_id=user_id, video_id=video_id, bucket_name="b",
        base_object_key=f"users/{user_id}/base/{video_id}.mp4", base_size_bytes=1000,
        filename="my_clip.mp4", title="my clip", duration_ms=900, lines=LINES, look=LOOK,
    )
    return video_id


def test_prepare_creates_a_video_without_an_export(db_conn):
    video_id = make_video(db_conn)
    row = db_conn.execute("SELECT * FROM videos WHERE id = %s", (video_id,)).fetchone()
    assert row["status"] == "ready" and row["object_key"] is None and row["size_bytes"] is None
    assert row["base_size_bytes"] == 1000
    caps = repository.get_captions(db_conn, video_id, USER.id)
    assert caps["revision"] == 1 and caps["words"] == LINES and caps["style"] == LOOK


def test_read_gives_a_link_to_the_clean_video(client, use_conn, fake_storage):
    video_id = make_video(use_conn)
    data = client.get(f"/api/v1/videos/{video_id}/captions").json()
    assert data["name"] == "my clip" and data["revision"] == 1 and data["lines"] == LINES
    assert f"users/{USER.id}/base/{video_id}.mp4" in data["video_url"]


def test_another_users_video_is_not_found(client, use_conn, fake_storage):
    video_id = make_video(use_conn, user_id=OTHER.id)
    assert client.get(f"/api/v1/videos/{video_id}/captions").status_code == 404
    assert client.put(f"/api/v1/videos/{video_id}/captions", json=body()).status_code == 404


def test_save_bumps_the_revision_and_rejects_a_stale_one(client, use_conn, fake_storage):
    video_id = make_video(use_conn)
    edited = [{"id": 1, "words": [{"text": "Bye", "start": 0, "end": 0.5}]}]
    first = client.put(f"/api/v1/videos/{video_id}/captions", json=body(lines=edited, revision=1))
    assert first.status_code == 200 and first.json() == {"revision": 2}
    stale = client.put(f"/api/v1/videos/{video_id}/captions", json=body(lines=edited, revision=1))
    assert stale.status_code == 409
    assert client.get(f"/api/v1/videos/{video_id}/captions").json()["lines"] == edited


def test_preview_uses_the_clean_video_but_download_needs_an_export(client, use_conn, fake_storage):
    video_id = make_video(use_conn)
    assert client.get(f"/api/v1/videos/{video_id}/download?inline=true").status_code == 200
    assert client.get(f"/api/v1/videos/{video_id}/download").status_code == 409


def test_the_oldest_video_is_demoted_with_its_clean_file(use_conn):
    first = make_video(use_conn)
    for _ in range(5):
        make_video(use_conn)
    row = use_conn.execute("SELECT status FROM videos WHERE id = %s", (first,)).fetchone()
    assert row["status"] == "deleting"
    pending = repository.list_deleting_videos(use_conn, limit=10)
    assert any(p["id"] == first and p["base_object_key"] for p in pending)


# ---------------------------------------------------------------------------- export


def test_export_requires_authentication():
    assert TestClient(app).post(f"/api/v1/videos/{uuid4()}/export").status_code == 401


def activate(conn, user_id=USER.id):
    conn.execute("UPDATE app_users SET access_status = 'active' WHERE id = %s", (user_id,))


def test_export_queues_one_render_job_and_repeating_returns_it(client, use_conn, fake_storage):
    video_id = make_video(use_conn)
    activate(use_conn)
    first = client.post(f"/api/v1/videos/{video_id}/export")
    assert first.status_code == 202, first.text
    job = first.json()
    assert job["feature_code"] == "render" and job["status"] == "queued" and job["video_id"] == str(video_id)
    again = client.post(f"/api/v1/videos/{video_id}/export")
    assert again.json()["job_id"] == job["job_id"]


def test_export_of_another_users_video_is_not_found(client, use_conn, fake_storage):
    video_id = make_video(use_conn, user_id=OTHER.id)
    activate(use_conn)
    assert client.post(f"/api/v1/videos/{video_id}/export").status_code == 404


def test_waiting_list_users_cannot_export(client, use_conn, fake_storage):
    video_id = make_video(use_conn)
    use_conn.execute("UPDATE app_users SET access_status = 'waitlist' WHERE id = %s", (USER.id,))
    assert client.post(f"/api/v1/videos/{video_id}/export").status_code == 403


def test_finishing_an_export_attaches_the_file_and_allows_download(client, use_conn, fake_storage):
    video_id = make_video(use_conn)
    activate(use_conn)
    job_id = client.post(f"/api/v1/videos/{video_id}/export").json()["job_id"]
    use_conn.execute("UPDATE edit_jobs SET status='processing', worker_id='w' WHERE id=%s", (job_id,))
    repository.finalize_render(
        use_conn, job_id=UUID(job_id), user_id=USER.id, video_id=video_id,
        object_key=f"users/{USER.id}/videos/{video_id}.mp4", size_bytes=5000, revision=1,
    )
    status_now = client.get(f"/api/v1/jobs/{job_id}").json()
    assert status_now["status"] == "succeeded" and status_now["video_id"] == str(video_id)
    link = client.get(f"/api/v1/videos/{video_id}/download")
    assert link.status_code == 200 and "my-clip-captioned.mp4" in link.json()["url"]
    assert client.get(f"/api/v1/videos/{video_id}/captions").json()["exported_revision"] == 1


def test_exports_do_not_use_up_the_new_video_allowance(use_conn):
    video_id = make_video(use_conn)
    activate(use_conn)
    repository.insert_render_job(use_conn, user_id=USER.id, video_id=video_id, revision=1)
    assert repository.count_recent_jobs(use_conn, USER.id, seconds=3600) == 1  # only the caption job
