"""QA-аудит (уведомления, push, почта): отказ от уведомлений, нет данных покупателей, сбой отправки не ломает
запрос и не дублирует уведомления. Сеть подменена (httpx.MockTransport, подмена почты)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import billing, mailer, push
from app.config import settings
from app.db import engine
from app.models import NotificationSettings, Shop, User
from tests.conftest import login
from tests.test_billing import T0, _shop, _start_trial_directly, enforced  # noqa: F401 — фикстура

ALMATY_23 = datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc)  # 23:00 по Алматы


def _user(client, email):
    tokens = login(client, email)
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    with DbSession(engine) as db:
        uid = db.scalars(select(User.id).where(User.email == email)).one()
    return h, uid


def test_opt_out_is_respected_for_weekly_and_minus(client):
    _h, uid = _user(client, "push-optout@example.com")
    with DbSession(engine) as db:
        assert push.enqueue(db, uid, "weekly", "Сводка", "x") is None  # по умолчанию выключено
        assert push.enqueue(db, uid, "minus", "Минус", "x") is None
        db.add(NotificationSettings(user_id=uid, weekly_summary=True, product_in_minus=False, quiet_hours=False))
        db.commit()
        assert push.enqueue(db, uid, "weekly", "Сводка", "x") is not None
        assert push.enqueue(db, uid, "minus", "Минус", "x") is None


def test_settings_endpoint_roundtrip_and_demo_has_no_push(client, demo):
    h, _uid = _user(client, "push-settings@example.com")
    r = client.patch("/v1/notification-settings", json={"weekly_summary": True, "quiet_hours": True}, headers=h)
    assert r.status_code == 200 and r.json() == {"product_in_minus": False, "weekly_summary": True, "quiet_hours": True}
    assert client.get("/v1/notification-settings", headers=h).json()["weekly_summary"] is True
    r = client.post("/v1/devices/push-token", json={"token": "ExponentPushToken[demo-device]", "platform": "ios"},
                    headers=demo["headers"])
    assert r.status_code == 403


def test_quiet_hours_move_push_to_9_almaty():
    t = push.send_time(ALMATY_23, quiet=True)
    assert t == datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)  # 09:00 Алматы
    assert push.send_time(ALMATY_23, quiet=False) == ALMATY_23


def test_deactivated_account_gets_no_push(client):
    _h, uid = _user(client, "push-deact@example.com")
    with DbSession(engine) as db:
        db.get(User, uid).deactivated_at = datetime.now(timezone.utc)
        db.commit()
        assert push.enqueue(db, uid, "stock", "Склад", "x") is None


def test_weekly_summary_has_no_buyer_data(client):
    h, uid = _user(client, "push-weekly@example.com")
    sid = _shop(client, h)
    with DbSession(engine) as db:
        db.add(NotificationSettings(user_id=uid, weekly_summary=True, product_in_minus=False, quiet_hours=False))
        db.commit()
        monday_9 = datetime(2026, 12, 7, 4, 10, tzinfo=timezone.utc)  # понедельник 09:10 Алматы
        assert push.weekly_summary_due(db, monday_9) == 1
        assert push.weekly_summary_due(db, monday_9) == 0  # раз в неделю
        msg = db.scalars(select(push.PushMessage).where(push.PushMessage.user_id == uid)).one()
        assert "@" not in msg.body and "+7" not in msg.body and sid not in msg.body
        assert json.loads(msg.data_json) == {"screen": "overview"}


def _queue_two(client):
    ids = []
    for i in range(2):
        _h, uid = _user(client, f"push-batch{i}@example.com")
        with DbSession(engine) as db:
            db.add(push.DeviceToken(token=f"ExponentPushToken[dev{i}]", user_id=uid, platform="ios"))
            m = push.enqueue(db, uid, "stock", "Склад: Кружка", "Остаток: 3 шт.", now=T0)
            db.commit()
            ids.append(m.id)
    return ids


def test_expo_http_error_keeps_message_for_retry(client, monkeypatch):
    ids = _queue_two(client)
    monkeypatch.setattr(settings, "push_mode", "expo")
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            return httpx.Response(500, json={"errors": ["down"]})
        return httpx.Response(200, json={"data": [{"status": "ok"}]})

    monkeypatch.setattr(push, "transport", httpx.MockTransport(handler))
    with DbSession(engine) as db:
        assert push.dispatch_due(db, T0 + timedelta(minutes=1)) == 1
        sent = {m.id: m.sent_at for m in db.scalars(select(push.PushMessage)).all()}
    assert sent[ids[0]] is None and sent[ids[1]] is not None
    assert all("Остаток" in c[0]["body"] for c in calls)


def test_expo_device_not_registered_token_is_removed(client, monkeypatch):
    _queue_two(client)
    monkeypatch.setattr(settings, "push_mode", "expo")
    monkeypatch.setattr(push, "transport", httpx.MockTransport(lambda r: httpx.Response(
        200, json={"data": [{"status": "error", "details": {"error": "DeviceNotRegistered"}}]})))
    with DbSession(engine) as db:
        push.dispatch_due(db, T0 + timedelta(minutes=1))
        assert db.scalars(select(push.DeviceToken)).all() == []


@pytest.mark.xfail(strict=True, reason="QA-API-20: ответ Expo 200 не-JSON (или любая не-HTTPError ошибка) роняет "
                                       "dispatch_due до общего commit — уже доставленные в этом проходе уведомления "
                                       "не помечаются отправленными и уходят повторно")
def test_non_json_expo_reply_does_not_resend_delivered_messages(client, monkeypatch):
    ids = _queue_two(client)
    monkeypatch.setattr(settings, "push_mode", "expo")
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(200, json={"data": [{"status": "ok"}]})
        return httpx.Response(200, content=b"<html>gateway</html>", headers={"Content-Type": "text/html"})

    monkeypatch.setattr(push, "transport", httpx.MockTransport(handler))
    with DbSession(engine) as db:
        try:
            push.dispatch_due(db, T0 + timedelta(minutes=1))
        except Exception:  # noqa: BLE001 — проверяем последствия, а не тип исключения
            pass
    with DbSession(engine) as db:
        first = db.get(push.PushMessage, ids[0])
        assert first.sent_at is not None


def test_login_code_mail_failure_is_clean_503(client, monkeypatch):
    def boom(*a, **k):
        raise mailer.MailError("почта недоступна")

    monkeypatch.setattr(mailer, "_deliver", boom)
    r = client.post("/v1/auth/email/start", json={"email": "mailfail@example.com"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "mail_unavailable"
    assert "mailfail@example.com" not in r.text


def test_smtp_failure_log_has_no_address_or_code(monkeypatch, caplog):
    import logging
    import smtplib

    class Broken:
        def __init__(self, *a, **k):
            raise smtplib.SMTPConnectError(421, b"down")

    monkeypatch.setattr(settings, "smtp_host", "smtp.invalid")
    monkeypatch.setattr(smtplib, "SMTP", Broken)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(mailer.MailError):
        mailer.send_code_email("secret-user@example.com", "123456")
    assert "secret-user@example.com" not in caplog.text and "123456" not in caplog.text


@pytest.mark.xfail(strict=True, reason="QA-API-21: сбой почты в ежедневной задаче хранения (run_retention) не "
                                       "перехватывается: падает весь проход, остальные магазины без писем и удаления")
def test_retention_mail_failure_for_one_shop_does_not_stop_others(client, enforced, monkeypatch):
    shops = []
    for i in range(2):
        h, _uid = _user(client, f"retention{i}@example.com")
        sid = _shop(client, h, name=f"Магазин {i}")
        with DbSession(engine) as db:
            _start_trial_directly(db, db.get(Shop, sid), now=T0 - timedelta(days=15))
        shops.append(sid)
    calls = []

    def flaky(to, subject, text):
        calls.append(to)
        if len(calls) == 1:
            raise mailer.MailError("почта недоступна")

    monkeypatch.setattr(billing, "send_notice_email", flaky)
    with DbSession(engine) as db:
        try:
            done = billing.run_retention(db, now=T0)
        except mailer.MailError:
            done = []
    assert len(calls) == 2 and len(done) >= 1
