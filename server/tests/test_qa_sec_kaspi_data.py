"""QA-SEC (аудит безопасности 10.12.2026): токен Kaspi (шифрование, нигде не возвращается и не пишется в журнал),
полнота удаления аккаунта, конфигурация ключа.
"""

from __future__ import annotations

import io
import logging
import time
import zipfile
from datetime import timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session as DbSession

from app import api as api_module
from app import kaspi as kaspi_service
from app.admin import FeatureFlag, totp_code
from app.config import settings
from app.db import Base, engine
from app.kaspi_client import KaspiClient
from app.models import KaspiConnection
from app.timeutil import utc_now
from tests.conftest import confirm_age, login
from tests.kaspi_mock import VALID_TOKEN, MockKaspi

ADMIN = "sec-admin@example.com"


def _flag(value: bool) -> None:
    with DbSession(engine) as db:
        row = db.get(FeatureFlag, "kaspi_connection") or FeatureFlag(key="kaspi_connection")
        row.enabled = value
        row.updated_at = utc_now()
        db.add(row)
        db.commit()


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(settings, "kaspi_connection_enabled", True)
    monkeypatch.setattr(settings, "admin_email", ADMIN)
    _flag(True)
    m = MockKaspi()

    def factory(token, **kwargs):
        return KaspiClient(token, transport=m.transport(), sleep=lambda s: None, min_interval=0)

    monkeypatch.setattr(api_module, "KaspiClient", factory)
    monkeypatch.setattr(kaspi_service, "client_for", lambda conn: factory(kaspi_service.decrypt_token(conn.token_enc)))
    return m


def _seller(client, email):
    tokens = login(client, email)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    confirm_age(client, headers)
    shop_id = client.post("/v1/shops", headers=headers, json={"name": "Магазин " + email}).json()["id"]
    client.post("/v1/me/onboarding/complete", headers=headers)
    return headers, shop_id


def _connect(client, headers, shop_id, seller="SELLER-SEC", token=VALID_TOKEN):
    return client.post(f"/v1/shops/{shop_id}/kaspi/connection", headers=headers,
                       json={"seller_id": seller, "token": token})


def _admin(client):
    tokens = login(client, ADMIN)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    secret = client.post("/v1/admin/2fa/setup", headers=headers).json()["secret"]
    assert client.post("/v1/admin/2fa/enable", headers=headers, json={"code": totp_code(secret)}).status_code == 200
    r = client.post("/v1/admin/session", headers=headers, json={"code": totp_code(secret, at=time.time() + 30)})
    return {**headers, "X-Admin-Session": r.json()["admin_session"]}


def test_kaspi_token_encrypted_at_rest_and_never_returned(client, env, caplog):
    caplog.set_level(logging.DEBUG)
    h, shop = _seller(client, "kaspi-sec@example.com")
    r = _connect(client, h, shop)
    assert r.status_code == 201, r.text
    assert VALID_TOKEN not in r.text
    with DbSession(engine) as db:
        conn = db.get(KaspiConnection, shop)
        assert VALID_TOKEN not in conn.token_enc
        assert kaspi_service.decrypt_token(conn.token_enc) == VALID_TOKEN
        # ни в одной таблице базы открытого токена нет
        for table in Base.metadata.sorted_tables:
            for row in db.execute(table.select()).all():
                assert VALID_TOKEN not in str(tuple(row)), table.name
    responses = [client.get(f"/v1/shops/{shop}/kaspi/connection", headers=h),
                 client.post(f"/v1/shops/{shop}/kaspi/sync", headers=h),
                 client.get("/v1/me", headers=h), client.get("/v1/shops", headers=h)]
    for resp in responses:
        assert VALID_TOKEN not in resp.text
    z = zipfile.ZipFile(io.BytesIO(client.get("/v1/me/export", headers=h).content))
    assert all(VALID_TOKEN.encode() not in z.read(n) for n in z.namelist())
    adm = _admin(client)
    number = client.get("/v1/me", headers=h).json()["seller_number"]
    assert VALID_TOKEN not in client.get(f"/v1/admin/sellers/{number}", headers=adm).text
    assert VALID_TOKEN not in client.get("/v1/admin/special-access", headers=adm).text
    assert VALID_TOKEN not in caplog.text


def test_rejected_kaspi_token_is_not_echoed_or_logged(client, env, caplog):
    caplog.set_level(logging.DEBUG)
    h, shop = _seller(client, "kaspi-bad@example.com")
    bad = "totally-wrong-token-XYZ987"
    r = _connect(client, h, shop, token=bad)
    assert r.status_code in (422, 502, 503), r.text
    assert bad not in r.text
    assert bad not in caplog.text
    with DbSession(engine) as db:
        assert db.get(KaspiConnection, shop) is None


def test_kaspi_routes_are_owner_only(client, env):
    ha, shop_a = _seller(client, "kaspi-own-a@example.com")
    hb, _ = _seller(client, "kaspi-own-b@example.com")
    assert _connect(client, ha, shop_a).status_code == 201
    for method, path, body in [("GET", f"/v1/shops/{shop_a}/kaspi/connection", None),
                               ("POST", f"/v1/shops/{shop_a}/kaspi/sync", None),
                               ("PUT", f"/v1/shops/{shop_a}/kaspi/stores", {"store_ids": ["X"]}),
                               ("POST", f"/v1/shops/{shop_a}/kaspi/connection", {"seller_id": "S", "token": "zzzzzzzzzz"}),
                               ("DELETE", f"/v1/shops/{shop_a}/kaspi/connection", None)]:
        r = client.request(method, path, headers=hb, json=body) if body else client.request(method, path, headers=hb)
        assert r.status_code in (403, 404), (path, r.status_code)
    # тот же магазин Kaspi (seller_id) к другому аккаунту — отказ
    _, shop_b = _seller(client, "kaspi-own-c@example.com")


def test_same_kaspi_seller_cannot_be_bound_to_second_account(client, env):
    ha, shop_a = _seller(client, "bind-a@example.com")
    hb, shop_b = _seller(client, "bind-b@example.com")
    assert _connect(client, ha, shop_a, seller="ONE-SELLER").status_code == 201
    r = _connect(client, hb, shop_b, seller="ONE-SELLER")
    assert r.status_code == 409


def test_price_list_needs_secret_key(client, env):
    h, shop = _seller(client, "price-sec@example.com")
    assert _connect(client, h, shop).status_code == 201
    with DbSession(engine) as db:
        key = db.get(KaspiConnection, shop).price_key
    assert len(key) >= 32
    for wrong in ("", "x", key[:-1] + ("A" if key[-1] != "A" else "B"), "../" + key):
        r = client.get(f"/v1/kaspi/price/{shop}/{wrong}")
        assert r.status_code in (404, 405), (wrong, r.status_code)


def test_production_refuses_kaspi_without_key(monkeypatch):
    from app.config import production_config_problems

    monkeypatch.setenv("SATTI_ENV", "production")
    monkeypatch.setattr(settings, "kaspi_connection_enabled", True)
    monkeypatch.setattr(settings, "kaspi_key", "")
    assert any("SATTI_KASPI_KEY" in p for p in production_config_problems())


def test_decrypt_with_wrong_key_fails_closed(monkeypatch):
    from cryptography.fernet import Fernet

    from app.kaspi_client import KaspiAuthError

    monkeypatch.setattr(settings, "kaspi_key", Fernet.generate_key().decode())
    enc = kaspi_service.encrypt_token("abc-secret")
    monkeypatch.setattr(settings, "kaspi_key", Fernet.generate_key().decode())
    with pytest.raises(KaspiAuthError) as exc:
        kaspi_service.decrypt_token(enc)
    assert "abc-secret" not in str(exc.value)


# ---------- удаление аккаунта: ничего, что указывает на пользователя или его магазин ----------

ALLOWED_AFTER_DELETE = {
    "audit_events",  # журнал: только идентификаторы и действие (без ПДн) — см. отчёт QA-SEC
}


def test_account_deletion_leaves_no_rows_referencing_user_or_shop(client, env):
    h, shop = _seller(client, "gone@example.com")
    assert _connect(client, h, shop).status_code == 201
    client.post(f"/v1/shops/{shop}/kaspi/sync", headers=h)
    client.post(f"/v1/shops/{shop}/expenses", headers=h,
                json={"kind": "other", "amount": "100", "period_start": "2026-12-01", "period_end": "2026-12-02"})
    client.post(f"/v1/shops/{shop}/ai/ask", headers=h, json={"question": "Прибыль за неделю?"})
    client.post("/v1/devices/push-token", headers=h, json={"token": "ExponentPushToken[gone-sec]", "platform": "ios"})
    client.patch("/v1/notification-settings", headers=h, json={"weekly_summary": True})
    client.post("/v1/me/support-access", headers=h)
    me = client.get("/v1/me", headers=h).json()
    user_id = me["id"]
    outbox = settings.outbox_dir
    before = set(outbox.glob("*.eml"))
    client.post("/v1/me/deletion/start", headers=h)
    code = sorted(set(outbox.glob("*.eml")) - before)[-1].read_text(encoding="utf-8").split("Ваш код: ")[1].split()[0]
    assert client.post("/v1/me/deletion/confirm", headers=h, json={"code": code}).status_code == 200
    leftovers = {}
    with DbSession(engine) as db:
        for table in Base.metadata.sorted_tables:
            for row in db.execute(table.select()).mappings().all():
                values = [str(v) for v in row.values() if v is not None]
                if any(v in (user_id, shop, "gone@example.com") for v in values):
                    leftovers.setdefault(table.name, 0)
                    leftovers[table.name] += 1
    unexpected = {k: v for k, v in leftovers.items() if k not in ALLOWED_AFTER_DELETE}
    assert unexpected == {}, unexpected
