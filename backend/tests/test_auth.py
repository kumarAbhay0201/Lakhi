import time
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import auth
from app.config import Settings
from app.main import app

BASE_URL = "https://ep-test.neonauth.us-east-1.aws.neon.tech/neondb/auth"
ORIGIN = "https://ep-test.neonauth.us-east-1.aws.neon.tech"

SIGNING_KEY = Ed25519PrivateKey.generate()
OTHER_KEY = Ed25519PrivateKey.generate()


def make_token(key=SIGNING_KEY, **overrides) -> str:
    now = int(time.time())
    claims = {
        "sub": str(uuid4()),
        "email": "Person@Example.com",
        "name": "Test Person",
        "iss": ORIGIN,
        "aud": ORIGIN,
        "iat": now,
        "exp": now + 900,
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="EdDSA", headers={"kid": "test-key"})


class FakeJWKSClient:
    def get_signing_key_from_jwt(self, token):
        return SimpleNamespace(key=SIGNING_KEY.public_key())


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: Settings(neon_auth_base_url=BASE_URL, _env_file=None))
    monkeypatch.setattr(auth, "_jwks_client", lambda url: FakeJWKSClient())


def test_valid_token_yields_user():
    sub = uuid4()
    user = auth._verify_token(make_token(sub=str(sub)))
    assert user.id == sub
    assert user.email == "Person@Example.com"
    assert user.name == "Test Person"


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(lambda: make_token(key=OTHER_KEY), id="bad-signature"),
        pytest.param(lambda: make_token(iss="https://evil.example.com"), id="wrong-issuer"),
        pytest.param(lambda: make_token(aud="https://evil.example.com"), id="wrong-audience"),
        pytest.param(lambda: make_token(exp=int(time.time()) - 10), id="expired"),
        pytest.param(lambda: make_token(sub="not-a-uuid"), id="non-uuid-subject"),
        pytest.param(lambda: make_token(sub=None), id="missing-subject"),
        pytest.param(lambda: "garbage", id="not-a-jwt"),
    ],
)
def test_invalid_tokens_are_rejected(token):
    with pytest.raises(HTTPException) as exc:
        auth._verify_token(token())
    assert exc.value.status_code == 401


def test_token_without_email_is_unprocessable():
    with pytest.raises(HTTPException) as exc:
        auth._verify_token(make_token(email=None))
    assert exc.value.status_code == 422


def test_hs256_token_signed_with_public_data_is_rejected():
    # Algorithm confusion: only EdDSA is accepted.
    token = jwt.encode(
        {"sub": str(uuid4()), "email": "a@b.co", "iss": ORIGIN, "aud": ORIGIN,
         "exp": int(time.time()) + 900},
        "secret-secret-secret-secret-secret-1234",
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc:
        auth._verify_token(token)
    assert exc.value.status_code == 401


def test_unconfigured_auth_is_503(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: Settings(neon_auth_base_url="", _env_file=None))
    with pytest.raises(HTTPException) as exc:
        auth._verify_token(make_token())
    assert exc.value.status_code == 503


def test_jwks_outage_is_503(monkeypatch):
    class Down:
        def get_signing_key_from_jwt(self, token):
            raise jwt.PyJWKClientConnectionError("down")

    monkeypatch.setattr(auth, "_jwks_client", lambda url: Down())
    with pytest.raises(HTTPException) as exc:
        auth._verify_token(make_token())
    assert exc.value.status_code == 503


@pytest.mark.parametrize("header", [None, "", "Bearer", "Bearer   ", "Basic abc"])
def test_endpoint_requires_bearer_token(header):
    headers = {"Authorization": header} if header is not None else {}
    response = TestClient(app).post("/api/v1/waiting-list/google", headers=headers)
    assert response.status_code == 401
