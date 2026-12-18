"""The job worker: takes queued "Make captions" jobs, and leaves a clean video plus timed words.

    python worker/run.py            # runs until stopped (Ctrl+C)
    python worker/run.py --once     # handle one job if there is one, then stop

Needs worker/.env (never committed): DATABASE_URL and the S3_* settings of the same environment as the
site (dev with dev, production with production). For each job it:
  1. downloads the uploaded clips from the bucket,
  2. joins them into one 1080x1920 video and writes the speech to timed words,
  3. stores the clean video, creates the video and its captions in the database, marks the job done,
  4. deletes the uploaded clips.
The review room then opens that video. Export is a second kind of job ("render"): it burns the saved
captions into the clean video and stores the finished file, which Download then serves.
"""

import argparse
import logging
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "backend"))


def load_env(path: Path) -> None:
    """KEY=value lines; values already in the environment win. No quoting rules beyond stripping quotes."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env(HERE / ".env")

import review
from app import maintenance, repository, storage
from app.db import close_pool, connection

log = logging.getLogger("lakhi.worker")
WORKER_ID = f"{socket.gethostname()}-{os.getpid()}"
POLL_SECONDS = 4
HEARTBEAT_SECONDS = 20
MAINTENANCE_SECONDS = 300
ENGLISH_MODEL, OTHER_MODEL = "small.en", "small"


class Stopped(Exception):
    """The job was cancelled or given to another worker."""


class Failed(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Beat:
    """Keeps the job alive while a slow step runs; `check()` raises if it was cancelled."""

    def __init__(self, job_id):
        self.job_id, self.stage, self.lost = job_id, None, False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _ping(self) -> None:
        try:
            with connection() as conn:
                if not repository.heartbeat(conn, self.job_id, WORKER_ID, self.stage):
                    self.lost = True
        except Exception:  # a database blip must not kill a render; the next ping retries
            log.warning("heartbeat failed", exc_info=True)

    def _run(self) -> None:
        while not self._stop.wait(HEARTBEAT_SECONDS):
            self._ping()

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()

    def at(self, stage: str) -> None:
        self.stage = stage
        self._ping()
        self.check()

    def check(self) -> None:
        if self.lost:
            raise Stopped()


def process(job) -> None:
    job_id, user_id = job["id"], job["user_id"]
    language = (job["options"] or {}).get("language", "en")
    with connection() as conn:
        inputs = [
            r for r in conn.execute(
                "SELECT * FROM edit_job_inputs WHERE edit_job_id = %s AND input_type = 'clip' "
                "ORDER BY clip_number", (job_id,)
            ).fetchall()
        ]
    if not inputs:
        raise Failed("unreadable_media")

    client, bucket = storage.get_client(), storage.get_bucket()
    video_id = uuid4()
    with tempfile.TemporaryDirectory() as work_name, Beat(job_id) as beat:
        work = Path(work_name)
        beat.at("validating")
        sources = []
        for item in inputs:
            path = work / f"clip-{item['clip_number']}{Path(item['object_key']).suffix}"
            client.download_file(item["bucket_name"], item["object_key"], str(path))
            sources.append(path)

        beat.at("normalising")
        base = work / "base.mp4"
        try:
            review.join_clips(sources, base)
        except Exception as exc:
            raise Failed("unreadable_media") from exc

        beat.at("transcribing")
        lines, duration = review.transcribe(
            base, ENGLISH_MODEL if language == "en" else OTHER_MODEL, language, tick=beat.check
        )
        if not lines:
            raise Failed("no_audio")
        if duration > 185:
            raise Failed("too_long")

        beat.at("finalising")
        key = storage.base_key(user_id, video_id)
        client.upload_file(str(base), bucket, key, ExtraArgs={"ContentType": "video/mp4"})
        beat.check()
        name = inputs[0]["filename"]
        with connection() as conn:
            demoted = repository.finalize_prepare(
                conn, job_id=job_id, user_id=user_id, video_id=video_id, bucket_name=bucket,
                base_object_key=key, base_size_bytes=base.stat().st_size, filename=name,
                title=review_title(name), duration_ms=int(duration * 1000), lines=lines,
                look=review.DEFAULT_LOOK,
            )
        log.info("job %s done: video %s, %d lines, %d demoted", job_id, video_id, len(lines), len(demoted))

    try:
        storage.delete_prefix(storage.staging_prefix(user_id, job_id))
    except storage.StorageError:
        log.warning("could not delete the uploaded clips; the expiry rule will")


def render_export(job) -> None:
    """Burn the saved captions into the clean video and attach the finished file to the video."""
    job_id, user_id = job["id"], job["user_id"]
    with connection() as conn:
        source = repository.get_render_source(conn, job)
    if source is None or not source["base_object_key"]:
        raise Failed("video_missing")

    client, bucket = storage.get_client(), storage.get_bucket()
    with tempfile.TemporaryDirectory() as work_name, Beat(job_id) as beat:
        work = Path(work_name)
        beat.at("validating")
        base = work / "base.mp4"
        client.download_file(source["bucket_name"], source["base_object_key"], str(base))

        beat.at("encoding")
        finished = work / "captioned.mp4"
        try:
            review.render_video(base, source["words"], source["style"], finished)
        except Exception as exc:
            raise Failed("render_failed") from exc

        beat.at("finalising")
        key = storage.output_key(user_id, source["id"])
        client.upload_file(str(finished), bucket, key, ExtraArgs={"ContentType": "video/mp4"})
        beat.check()
        try:
            with connection() as conn:
                repository.finalize_render(
                    conn, job_id=job_id, user_id=user_id, video_id=source["id"], object_key=key,
                    size_bytes=finished.stat().st_size, revision=source["revision"],
                )
        except LookupError as exc:  # deleted while rendering: do not leave the file behind
            storage.delete_object(key)
            raise Failed("video_missing") from exc
    log.info("export %s done for video %s (revision %s)", job_id, source["id"], source["revision"])


def review_title(filename: str) -> str:
    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    return (stem or "Untitled video")[:120]


def handle_next() -> bool:
    with connection() as conn:
        job = repository.claim_next_job(conn, WORKER_ID)
    if job is None:
        return False
    log.info("job %s claimed", job["id"])
    try:
        if job["feature_code"] == repository.RENDER:
            render_export(job)
        else:
            process(job)
    except Stopped:
        log.info("job %s was cancelled", job["id"])
    except Failed as exc:
        _fail(job, exc.code)
    except Exception:
        log.exception("job %s failed", job["id"])
        _fail(job, "processing_failed")
    return True


def _fail(job, code: str) -> None:
    with connection() as conn:
        repository.fail_job(conn, job["id"], WORKER_ID, code)
    log.info("job %s failed: %s", job["id"], code)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    last_maintenance = 0.0
    log.info("worker %s ready", WORKER_ID)
    try:
        while True:
            worked = handle_next()
            if time.monotonic() - last_maintenance > MAINTENANCE_SECONDS:
                maintenance.run_all()
                last_maintenance = time.monotonic()
            if args.once:
                break
            if not worked:
                time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        log.info("stopped")
    finally:
        close_pool()


if __name__ == "__main__":
    main()
