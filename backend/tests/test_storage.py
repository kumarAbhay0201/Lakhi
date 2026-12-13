from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from app import storage
from app.config import Settings

USER = UUID("11111111-1111-1111-1111-111111111111")
JOB = UUID("22222222-2222-2222-2222-222222222222")


def test_keys_are_built_from_server_ids_only():
    assert storage.input_key(USER, JOB, clip_number=3, extension=".mp4") == (
        f"staging/{USER}/{JOB}/clip-3.mp4"
    )
    assert storage.input_key(USER, JOB, clip_number=None, extension=".mov").endswith(
        "/inspiration.mov"
    )
    assert storage.output_key(USER, JOB) == f"users/{USER}/videos/{JOB}.mp4"
    assert storage.staging_prefix(USER, JOB) == f"staging/{USER}/{JOB}/"


def test_upload_url_pins_the_declared_size_and_type(monkeypatch):
    settings = Settings(
        s3_endpoint_url="https://s3.example.test",
        s3_bucket="b",
        s3_access_key_id="id",
        s3_secret_access_key="secret",
        _env_file=None,
    )
    monkeypatch.setattr(storage, "get_settings", lambda: settings)
    url = storage.presign_upload("staging/u/j/clip-1.mp4", content_type="video/mp4", size_bytes=1234)
    query = parse_qs(urlsplit(url).query)
    assert query["X-Amz-Expires"] == ["900"]
    signed = query["X-Amz-SignedHeaders"][0].split(";")
    assert "content-type" in signed and "content-length" in signed
    assert "secret" not in url
