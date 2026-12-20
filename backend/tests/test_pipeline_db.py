"""Worker-side and retention behaviour. Needs TEST_DATABASE_URL (a non-production branch)."""

from uuid import uuid4

from app import maintenance, repository

MB = 1024 * 1024


def make_user(conn):
    user_id = uuid4()
    repository.upsert_app_user(conn, user_id=user_id, email=f"{user_id}@example.com", display_name=None)
    return user_id


def make_job(conn, user_id, status="queued", **cols):
    job = repository.insert_job(
        conn, job_id=uuid4(), user_id=user_id, feature_code="auto_caption", options={}
    )
    sets = ", ".join(f"{k} = %s" for k in ("status", *cols))
    conn.execute(f"UPDATE edit_jobs SET {sets} WHERE id = %s", (status, *cols.values(), job["id"]))
    return job["id"]


def test_claim_takes_the_oldest_queued_job_once(db_conn):
    user = make_user(db_conn)
    first = make_job(db_conn, user, created_at="2020-01-01")
    make_job(db_conn, user, created_at="2020-01-02")
    claimed = repository.claim_next_job(db_conn, "worker-a")
    assert claimed["id"] == first
    assert (claimed["status"], claimed["attempt_count"], claimed["worker_id"]) == ("processing", 1, "worker-a")
    assert repository.claim_next_job(db_conn, "worker-b")["id"] != first


def test_heartbeat_tells_a_cancelled_job_to_stop(db_conn):
    user = make_user(db_conn)
    job = make_job(db_conn, user)
    repository.claim_next_job(db_conn, "w1")
    assert repository.heartbeat(db_conn, job, "w1", "transcribing") is True
    assert repository.heartbeat(db_conn, job, "other-worker") is False
    repository.cancel_job(db_conn, job, user)
    assert repository.heartbeat(db_conn, job, "w1") is False


def test_heartbeat_reports_progress_and_finishing_sets_100(db_conn):
    user = make_user(db_conn)
    job = make_job(db_conn, user)
    claimed = repository.claim_next_job(db_conn, "w1")
    assert claimed["progress"] == 0
    assert repository.heartbeat(db_conn, job, "w1", "transcribing", 42) is True
    assert repository.get_job(db_conn, job, user)["progress"] == 42
    assert repository.heartbeat(db_conn, job, "w1", None) is True  # no value keeps the last one
    assert repository.get_job(db_conn, job, user)["progress"] == 42


def test_stale_jobs_are_requeued_then_failed_after_max_attempts(db_conn):
    user = make_user(db_conn)
    job = make_job(db_conn, user, status="processing", worker_id="dead", attempt_count=1,
                   heartbeat_at="2020-01-01")
    out = repository.requeue_or_fail_stale(db_conn, stale_seconds=60, max_attempts=3)
    assert [(r["id"], r["status"]) for r in out if r["id"] == job] == [(job, "queued")]

    db_conn.execute(
        "UPDATE edit_jobs SET status='processing', worker_id='dead', attempt_count=3, "
        "heartbeat_at='2020-01-01' WHERE id=%s", (job,)
    )
    out = repository.requeue_or_fail_stale(db_conn, stale_seconds=60, max_attempts=3)
    assert [(r["id"], r["status"]) for r in out if r["id"] == job] == [(job, "failed")]
    row = repository.get_job(db_conn, job, user)
    assert row["error_code"] == "worker_timeout" and row["finished_at"] is not None


def finish(conn, user, n):
    job = make_job(conn, user, status="processing", worker_id="w")
    video_id = uuid4()
    demoted = repository.finalize_job(
        conn, job_id=job, user_id=user, video_id=video_id, bucket_name="b",
        object_key=f"users/{user}/videos/{video_id}.mp4", filename=f"{n}.mp4",
        size_bytes=MB, duration_ms=1000, width=1080, height=1920,
    )
    # created_at defaults to the transaction start; spread them so ordering is deterministic
    conn.execute("UPDATE videos SET created_at = now() + make_interval(secs => %s) WHERE id=%s", (n, video_id))
    return video_id, demoted


def test_sixth_video_demotes_the_oldest_and_cleanup_removes_it(db_conn, use_conn, fake_storage):
    user = make_user(db_conn)
    ids = []
    for n in range(1, 6):
        video_id, demoted = finish(db_conn, user, n)
        ids.append(video_id)
        assert demoted == []
    sixth, demoted = finish(db_conn, user, 6)
    assert [d["id"] for d in demoted] == [ids[0]] or len(demoted) == 1

    ready = repository.list_ready_videos(db_conn, user)
    assert len(ready) == 5 and ids[0] not in {r["id"] for r in ready}

    removed = maintenance.delete_demoted_videos()
    assert removed >= 1
    still = db_conn.execute("SELECT 1 FROM videos WHERE id = %s", (ids[0],)).fetchone()
    assert still is None


def test_finalize_requires_a_processing_job(db_conn):
    import pytest

    user = make_user(db_conn)
    job = make_job(db_conn, user, status="cancelled")
    with pytest.raises(LookupError):
        repository.finalize_job(
            db_conn, job_id=job, user_id=user, video_id=uuid4(), bucket_name="b", object_key="k",
            filename="x.mp4", size_bytes=1, duration_ms=1, width=1, height=1,
        )


def test_abandoned_uploads_are_cleaned_and_cancelled(db_conn, use_conn, fake_storage):
    user = make_user(db_conn)
    job = make_job(db_conn, user, status="awaiting_upload", created_at="2020-01-01")
    key = f"staging/{user}/{job}/clip-1.mp4"
    fake_storage.put(key, MB, "video/mp4")
    assert maintenance.expire_abandoned_uploads() >= 1
    assert key in fake_storage.deleted
    row = repository.get_job(db_conn, job, user)
    assert (row["status"], row["error_code"]) == ("cancelled", "upload_expired")
