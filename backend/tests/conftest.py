import os
from contextlib import contextmanager

import psycopg
import pytest
from psycopg.rows import dict_row

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def db_conn():
    """A connection to a NON-production Neon branch; always rolled back."""
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    with psycopg.connect(TEST_DATABASE_URL, row_factory=dict_row, prepare_threshold=None) as c:
        yield c
        c.rollback()


@pytest.fixture
def use_conn(db_conn, monkeypatch):
    """Make the API/maintenance code run inside the test's rolled-back transaction."""

    @contextmanager
    def fake_connection():
        yield db_conn

    from app import admin, captions, jobs, library, mail, maintenance, me

    for module in (admin, captions, jobs, library, mail, maintenance, me):
        monkeypatch.setattr(module, "connection", fake_connection)
    return db_conn


class FakeStorage:
    """In-memory stand-in for app.storage so API tests need no network."""

    def __init__(self):
        self.objects: dict[str, dict] = {}
        self.deleted: list[str] = []

    def install(self, monkeypatch):
        from app import storage

        monkeypatch.setattr(storage, "get_bucket", lambda: "test-bucket")
        monkeypatch.setattr(
            storage,
            "presign_upload",
            lambda key, content_type, size_bytes: f"https://s3.test/{key}?ct={content_type}&n={size_bytes}",
        )
        monkeypatch.setattr(
            storage, "presign_download", lambda key, filename, inline=False, expires_in=None: f"https://s3.test/{key}?dl={filename}&inline={inline}"
        )
        monkeypatch.setattr(
            storage,
            "head_object",
            lambda key: storage.ObjectInfo(**self.objects[key]) if key in self.objects else None,
        )
        monkeypatch.setattr(storage, "delete_object", self._delete)
        monkeypatch.setattr(storage, "delete_prefix", self._delete_prefix)
        return self

    def put(self, key, size_bytes, content_type):
        self.objects[key] = {"size_bytes": size_bytes, "content_type": content_type}

    def _delete(self, key):
        self.objects.pop(key, None)
        self.deleted.append(key)

    def _delete_prefix(self, prefix):
        keys = [k for k in self.objects if k.startswith(prefix)]
        for k in keys:
            self._delete(k)
        return len(keys)


@pytest.fixture
def fake_storage(monkeypatch):
    return FakeStorage().install(monkeypatch)
