from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import mail, me, repository
from app.auth import AuthenticatedUser, get_current_user
from app.config import get_settings
from app.main import app


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("ZEPTOMAIL_API_TOKEN", "abc123")
    monkeypatch.setenv("ZEPTOMAIL_API_HOST", "api.zeptomail.test")
    monkeypatch.setenv("MAIL_FROM_ADDRESS", "hello@sublimer.test")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_token_gets_the_zoho_prefix_once():
    assert mail._authorization("abc") == "Zoho-enczapikey abc"
    assert mail._authorization(" Zoho-enczapikey abc ") == "Zoho-enczapikey abc"


def test_welcome_message_escapes_the_name_and_links_to_the_studio():
    subject, html, text = mail.welcome_message('<b>Ana</b> Lopez', "https://x.test/studio")
    assert "<b>Ana" not in html and "&lt;b&gt;Ana&lt;/b&gt;" in html
    assert 'href="https://x.test/studio"' in html and "https://x.test/studio" in text
    assert subject == "Welcome to Sublimer"
    assert 'src="https://x.test/email/welcome-v1.gif"' in html
    assert "coming soon" in html.lower()


def test_send_posts_to_zeptomail_with_the_expected_payload(configured, monkeypatch):
    seen = {}

    def fake_post(url, json, headers, timeout):
        seen.update(url=url, json=json, headers=headers)
        return httpx.Response(201, request=httpx.Request("POST", url))

    monkeypatch.setattr(mail.httpx, "post", fake_post)
    mail.send(to_email="a@b.test", to_name="Ana", subject="S", html="<p>h</p>", text="t")
    assert seen["url"] == "https://api.zeptomail.test/v1.1/email"
    assert seen["headers"]["Authorization"] == "Zoho-enczapikey abc123"
    assert seen["json"]["from"] == {"address": "hello@sublimer.test", "name": "Sublimer"}
    assert seen["json"]["to"][0]["email_address"] == {"address": "a@b.test", "name": "Ana"}


def test_nothing_is_claimed_or_sent_without_a_token(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("ZEPTOMAIL_API_TOKEN", "")
    monkeypatch.setattr(mail, "_claim", lambda uid: pytest.fail("must not claim"))
    assert mail.send_welcome_if_due(uuid4()) is False


def test_a_failed_send_releases_the_claim_so_the_next_visit_retries(configured, monkeypatch):
    released = []
    monkeypatch.setattr(mail, "_claim", lambda uid: {"email": "a@b.test", "display_name": "Ana"})
    monkeypatch.setattr(mail, "_release", released.append)

    def boom(**kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(mail, "send", boom)
    uid = uuid4()
    assert mail.send_welcome_if_due(uid) is False
    assert released == [uid]


def test_an_already_welcomed_person_gets_no_second_email(configured, monkeypatch):
    monkeypatch.setattr(mail, "_claim", lambda uid: None)
    monkeypatch.setattr(mail, "send", lambda **kw: pytest.fail("must not send"))
    assert mail.send_welcome_if_due(uuid4()) is False


def test_me_still_answers_when_the_welcome_email_breaks(monkeypatch):
    user = AuthenticatedUser(id=uuid4(), email="m@example.com", name="M")
    monkeypatch.setattr(me, "_load", lambda u: {"access_status": "active"})
    monkeypatch.setattr(mail, "configured", lambda: True)
    monkeypatch.setattr(mail, "_claim", lambda uid: (_ for _ in ()).throw(RuntimeError("db down")))
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = TestClient(app).get("/api/v1/me")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200 and response.json() == {"access_status": "active"}


def test_claim_is_atomic_and_only_for_active_people(db_conn, use_conn):
    uid = uuid4()
    repository.upsert_app_user(db_conn, user_id=uid, email=f"{uid}@t.test", display_name="Ana")
    assert mail._claim(uid) is None  # waiting-list people get nothing
    db_conn.execute("UPDATE app_users SET access_status = 'active' WHERE id = %s", (uid,))
    assert mail._claim(uid)["display_name"] == "Ana"
    assert mail._claim(uid) is None  # second visit: already claimed
    mail._release(uid)
    assert mail._claim(uid) is not None
