"""QA-SEC (аудит безопасности 10.12.2026): вход, коды, токены сессии, выход, удаление аккаунта, Apple/Google.

Тест с xfail(strict=True) — найденная слабость (QA-SEC-n в QA_AUDIT/SECURITY_AUDIT.md), а не повод менять ожидание.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession

from app import social_auth
from app.config import settings
from app.db import engine
from app.models import AuthCode, Session, User
from tests.conftest import confirm_age, login


def _start(client, email):
    outbox = settings.outbox_dir
    before = set(outbox.glob("*.eml")) if outbox.exists() else set()
    assert client.post("/v1/auth/email/start", json={"email": email}).status_code == 202
    new = sorted(set(outbox.glob("*.eml")) - before)
    return new[-1].read_text(encoding="utf-8").split("Ваш код: ")[1].split()[0]


def _verify(client, email, code):
    return client.post("/v1/auth/email/verify", json={"email": email, "code": code, "accept_terms": True})


def _wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


# ---------- коды входа ----------

def test_login_code_is_single_use(client):
    code = _start(client, "once@example.com")
    assert _verify(client, "once@example.com", code).status_code == 200
    r = _verify(client, "once@example.com", code)
    assert r.status_code == 400


def test_login_code_expires(client):
    code = _start(client, "late@example.com")
    with DbSession(engine) as db:
        db.execute(update(AuthCode).values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
        db.commit()
    r = _verify(client, "late@example.com", code)
    assert r.status_code == 400 and r.json()["error"]["code"] == "code_expired"


def test_login_code_burns_after_max_attempts_even_if_then_correct(client):
    code = _start(client, "brute@example.com")
    for _ in range(settings.code_max_attempts):
        assert _verify(client, "brute@example.com", _wrong(code)).status_code == 400
    r = _verify(client, "brute@example.com", code)
    assert r.status_code == 429


def test_code_requests_are_limited_per_email(client):
    for _ in range(settings.code_requests_per_hour):
        assert client.post("/v1/auth/email/start", json={"email": "flood@example.com"}).status_code == 202
    assert client.post("/v1/auth/email/start", json={"email": "flood@example.com"}).status_code == 429


def test_code_is_bound_to_email(client):
    code = _start(client, "victim@example.com")
    _start(client, "attacker@example.com")
    assert _verify(client, "attacker@example.com", code).status_code == 400


def test_codes_and_tokens_are_stored_only_as_hashes(client):
    code = _start(client, "hash@example.com")
    tokens = _verify(client, "hash@example.com", code).json()
    with DbSession(engine) as db:
        row = db.scalar(select(AuthCode).where(AuthCode.email == "hash@example.com"))
        assert code not in row.code_hash
        sess = db.scalar(select(Session))
        assert tokens["access_token"] not in (sess.access_hash, sess.refresh_hash)
        assert tokens["refresh_token"] not in (sess.access_hash, sess.refresh_hash)


def test_session_tokens_have_enough_entropy_and_are_unique(client):
    seen = set()
    for i in range(5):
        t = login(client, f"ent{i}@example.com")
        for k in ("access_token", "refresh_token"):
            assert len(t[k]) >= 43  # secrets.token_urlsafe(32) — 256 бит
            assert t[k] not in seen
            seen.add(t[k])
    assert t["expires_in"] <= 15 * 60


# ---------- токены и выход ----------

def test_logout_revokes_access_and_refresh(client):
    t = login(client, "out@example.com")
    h = {"Authorization": f"Bearer {t['access_token']}"}
    assert client.get("/v1/me", headers=h).status_code == 200
    assert client.post("/v1/auth/logout", headers=h).status_code == 204
    assert client.get("/v1/me", headers=h).status_code == 401
    assert client.post("/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


def test_refresh_rotates_and_old_refresh_is_dead(client):
    t = login(client, "rot@example.com")
    r = client.post("/v1/auth/refresh", json={"refresh_token": t["refresh_token"]})
    assert r.status_code == 200
    assert client.post("/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


@pytest.mark.xfail(strict=True, reason="QA-SEC-3: повтор уже использованного refresh-токена (признак кражи) "
                                       "не гасит новую пару токенов, выданную при ротации")
def test_refresh_reuse_kills_whole_session_family(client):
    t = login(client, "family@example.com")
    new = client.post("/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).json()
    # повтор старого refresh (признак кражи) — по RFC 9700 §4.14.2 должна гаснуть и новая пара
    assert client.post("/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401
    assert client.get("/v1/me", headers={"Authorization": f"Bearer {new['access_token']}"}).status_code == 401


def test_token_types_are_not_interchangeable(client):
    t = login(client, "types@example.com")
    assert client.get("/v1/me", headers={"Authorization": f"Bearer {t['refresh_token']}"}).status_code == 401
    assert client.post("/v1/auth/refresh", json={"refresh_token": t["access_token"]}).status_code == 401


def test_expired_access_token_is_rejected(client):
    t = login(client, "exp@example.com")
    with DbSession(engine) as db:
        db.execute(update(Session).values(access_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
        db.commit()
    r = client.get("/v1/me", headers={"Authorization": f"Bearer {t['access_token']}"})
    assert r.status_code == 401


def test_expired_refresh_token_is_rejected(client):
    t = login(client, "rexp@example.com")
    with DbSession(engine) as db:
        db.execute(update(Session).values(refresh_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
        db.commit()
    assert client.post("/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


@pytest.mark.parametrize("header", ["", "Bearer", "Bearer ", "Basic abc", "bearer x' OR '1'='1", "Token abc"])
def test_malformed_authorization_is_401(client, header):
    assert client.get("/v1/me", headers={"Authorization": header}).status_code == 401


def test_account_deletion_kills_all_sessions(client):
    t1 = login(client, "del@example.com")
    t2 = login(client, "del@example.com")  # второй телефон
    h1 = {"Authorization": f"Bearer {t1['access_token']}"}
    outbox = settings.outbox_dir
    before = set(outbox.glob("*.eml"))
    assert client.post("/v1/me/deletion/start", headers=h1).status_code == 202
    code = sorted(set(outbox.glob("*.eml")) - before)[-1].read_text(encoding="utf-8").split("Ваш код: ")[1].split()[0]
    assert client.post("/v1/me/deletion/confirm", headers=h1, json={"code": code}).status_code == 200
    for t in (t1, t2):
        assert client.get("/v1/me", headers={"Authorization": f"Bearer {t['access_token']}"}).status_code == 401
        assert client.post("/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


def test_login_code_is_not_a_delete_code(client):
    """Код входа нельзя использовать как код удаления (разные назначения)."""
    t = login(client, "purpose@example.com")
    h = {"Authorization": f"Bearer {t['access_token']}"}
    code = _start(client, "purpose@example.com")
    assert client.post("/v1/me/deletion/confirm", headers=h, json={"code": code}).status_code == 400


def test_delete_code_attempts_are_limited(client):
    t = login(client, "delbrute@example.com")
    h = {"Authorization": f"Bearer {t['access_token']}"}
    outbox = settings.outbox_dir
    before = set(outbox.glob("*.eml"))
    client.post("/v1/me/deletion/start", headers=h)
    code = sorted(set(outbox.glob("*.eml")) - before)[-1].read_text(encoding="utf-8").split("Ваш код: ")[1].split()[0]
    for _ in range(settings.code_max_attempts):
        assert client.post("/v1/me/deletion/confirm", headers=h, json={"code": _wrong(code)}).status_code == 400
    assert client.post("/v1/me/deletion/confirm", headers=h, json={"code": code}).status_code == 400
    with DbSession(engine) as db:
        assert db.scalar(select(User).where(User.email == "delbrute@example.com")) is not None


@pytest.mark.xfail(strict=True, reason="QA-SEC-4: заблокированный администратором пользователь продолжает входить "
                                       "и получает новые токены (блокировка проверяется только на уровне магазина)")
def test_blocked_user_cannot_obtain_new_session(client):
    t = login(client, "blocked@example.com")
    with DbSession(engine) as db:
        db.execute(update(User).where(User.email == "blocked@example.com").values(blocked_at=datetime.now(timezone.utc)))
        db.commit()
    code = _start(client, "blocked@example.com")
    assert _verify(client, "blocked@example.com", code).status_code == 403


# ---------- Apple / Google ----------

KID = "qa-sec-kid"
AUD = "kz.satti.seller"


@pytest.fixture(scope="module")
def keypair():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def apple(monkeypatch, keypair):
    from jwt.algorithms import RSAAlgorithm

    jwk = RSAAlgorithm.to_jwk(keypair.public_key(), as_dict=True)
    jwk.update({"kid": KID, "alg": "RS256", "use": "sig"})
    monkeypatch.setattr(settings, "apple_client_id", AUD)
    monkeypatch.setattr(social_auth, "fetch_jwks", lambda provider: {"keys": [jwk]})
    return jwk


def _apple_token(key, alg="RS256", headers=None, **claims):
    now = int(time.time())
    body = {"iat": now, "exp": now + 600, "sub": "apple-sec-1", "email": "sec@privaterelay.appleid.com",
            "email_verified": "true", "aud": AUD, "iss": "https://appleid.apple.com"}
    body.update(claims)
    body = {k: v for k, v in body.items() if v is not None}
    return jwt.encode(body, key, algorithm=alg, headers=headers if headers is not None else {"kid": KID})


def test_apple_alg_none_is_refused(client, apple):
    tok = _apple_token(None, alg="none")
    r = client.post("/v1/auth/apple", json={"id_token": tok})
    assert r.status_code == 401


def test_apple_hs256_with_public_key_confusion_is_refused(client, apple, keypair):
    from cryptography.hazmat.primitives import serialization

    pem = keypair.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    import hashlib
    import hmac
    import base64
    import json

    def b64(b):
        return base64.urlsafe_b64encode(b).rstrip(b"=")
    now = int(time.time())
    header = b64(json.dumps({"alg": "HS256", "kid": KID, "typ": "JWT"}).encode())
    payload = b64(json.dumps({"iat": now, "exp": now + 600, "sub": "evil", "email": "evil@x.com", "email_verified": "true",
                              "aud": AUD, "iss": "https://appleid.apple.com"}).encode())
    sig = b64(hmac.new(pem, header + b"." + payload, hashlib.sha256).digest())
    r = client.post("/v1/auth/apple", json={"id_token": (header + b"." + payload + b"." + sig).decode()})
    assert r.status_code == 401


def test_apple_missing_or_unknown_kid_is_refused(client, apple, keypair):
    assert client.post("/v1/auth/apple", json={"id_token": _apple_token(keypair, headers={})}).status_code == 401
    assert client.post("/v1/auth/apple",
                       json={"id_token": _apple_token(keypair, headers={"kid": "other"})}).status_code == 401


@pytest.mark.parametrize("missing", ["exp", "sub", "aud", "iss", "iat"])
def test_apple_required_claims(client, apple, keypair, missing):
    r = client.post("/v1/auth/apple", json={"id_token": _apple_token(keypair, **{missing: None})})
    assert r.status_code == 401


def test_apple_google_token_on_apple_endpoint_is_refused(client, apple, keypair):
    tok = _apple_token(keypair, iss="https://accounts.google.com")
    assert client.post("/v1/auth/apple", json={"id_token": tok}).status_code == 401


def test_apple_wrong_nonce_is_refused(client, apple, keypair):
    import hashlib

    tok = _apple_token(keypair, nonce=hashlib.sha256(b"right").hexdigest())
    assert client.post("/v1/auth/apple", json={"id_token": tok, "nonce": "wrong"}).status_code == 401


@pytest.mark.xfail(strict=True, reason="QA-SEC-2: nonce необязателен и не выдаётся сервером — один и тот же "
                                       "id_token можно предъявить повторно и получить новую сессию (replay)")
def test_apple_id_token_cannot_be_replayed(client, apple, keypair):
    tok = _apple_token(keypair)
    assert client.post("/v1/auth/apple", json={"id_token": tok}).status_code == 200
    assert client.post("/v1/auth/apple", json={"id_token": tok}).status_code == 401
