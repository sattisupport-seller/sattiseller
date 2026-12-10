# ruff: noqa: F811 — фикстуры pytest импортируются из соседнего модуля и принимаются параметрами
"""QA-аудит (API + Kaspi): синхронизация заказов Kaspi на моке. Только мок, без сети.

Тесты с xfail(strict=True) показывают найденные ошибки (QA-API-n, см. QA_AUDIT/API_AUDIT.md).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import kaspi as kaspi_service
from app import kaspi_client
from app.db import engine
from app.kaspi_client import KaspiAuthError, KaspiClient, KaspiUnavailable, parse_entry
from app.models import KaspiConnection, Order, OrderItem, ReturnEvent
from tests.kaspi_mock import DAY_MS, VALID_TOKEN, MockKaspi, kaspi_code_of
from tests.test_kaspi import _connect, _import, _seller_xml, kaspi_on, mock  # noqa: F401 — фикстуры

NOW = lambda: datetime.now(timezone.utc)  # noqa: E731


def _sync(client, demo):
    return client.post(f"/v1/shops/{demo['shop_id']}/kaspi/sync", headers=demo["headers"])


def _orders(shop_id):
    with DbSession(engine) as db:
        return {o.number: o for o in db.scalars(select(Order).where(Order.shop_id == shop_id,
                                                                     Order.number.like("KC%"))).all()}


# ---------- идемпотентность, статусы, номера ----------

def test_resync_with_state_changes_is_idempotent(client, demo, kaspi_on, mock):
    _connect(client, demo)
    mock.generate(30, now=NOW(), days=10)
    assert _sync(client, demo).json()["added"] == 30
    by = _orders(demo["shop_id"])
    statuses = {o.status for o in by.values()}
    assert {"pending", "in_progress", "completed", "cancelled", "returned"} <= statuses
    # новый → выдан → возвращён; повторные синхронизации не дублируют заказы и возвраты
    code = next(o["id"] for o in mock.orders if o["attributes"]["state"] == "NEW")
    mock.set_state(code, "COMPLETED")
    s = _sync(client, demo).json()
    assert s["added"] == 0 and s["updated"] == 1
    mock.set_state(code, "RETURNED")
    _sync(client, demo)
    _sync(client, demo)
    by = _orders(demo["shop_id"])
    assert len(by) == 30 and by[code].status == "returned"
    with DbSession(engine) as db:
        items = db.scalars(select(OrderItem).where(OrderItem.order_id == by[code].id)).all()
        returned = db.scalar(select(func.coalesce(func.sum(ReturnEvent.returned_qty), 0))
                             .where(ReturnEvent.item_id.in_([i.id for i in items])))
        assert returned == sum(i.qty for i in items)  # возврат один раз, на всё количество


def test_cancelled_order_has_no_sale_and_number_is_api_id_with_cabinet_code(client, demo, kaspi_on, mock):
    _connect(client, demo)
    mock.generate(6, now=NOW(), days=5, state_cycle=["CANCELLED"])
    _sync(client, demo)
    by = _orders(demo["shop_id"])
    assert len(by) == 6
    for number, o in by.items():
        assert o.status == "cancelled"
        assert o.kaspi_code == kaspi_code_of(number)  # номер кабинета (code) хранится отдельно от id API


@pytest.mark.xfail(strict=True, reason="QA-API-11: поиск заказа: запрос приводится к нижнему регистру, а номер и "
                                       "code — нет; номер с буквами не находится по точному вводу")
def test_order_search_by_cabinet_code_is_case_insensitive(client, demo, kaspi_on, mock):
    _connect(client, demo)
    mock.generate(3, now=NOW(), days=5, state_cycle=["CANCELLED"])
    _sync(client, demo)
    code = kaspi_code_of(mock.orders[0]["id"])  # «NKC00000000», как в кабинете
    r = client.get(f"/v1/shops/{demo['shop_id']}/orders", params={"period": "30d", "q": code}, headers=demo["headers"])
    assert r.status_code == 200 and r.json()["total"] == 1


@pytest.mark.xfail(datetime.now().astimezone().utcoffset() != timedelta(0), strict=True, reason="QA-API-10: на SQLite время из БД без пояса; карточка/список заказов делают "
                                       "naive.astimezone() — берётся пояс ОС сервера, а не UTC (сдвиг времени и даты)")
def test_creation_date_ms_epoch_is_utc_and_local_day_is_almaty(client, demo, kaspi_on, mock):
    """19:30 UTC = 00:30 следующего дня в Алматы (UTC+5)."""
    _connect(client, demo)
    day = (NOW() - timedelta(days=3)).replace(hour=19, minute=30, second=0, microsecond=0)
    ms = int(day.timestamp() * 1000)
    mock.orders.append({"id": "KC77777777", "type": "orders",
                        "attributes": {"state": "NEW", "creationDate": ms, "completionDate": None,
                                       "paymentMode": "PREPAID"}})
    mock.entries["KC77777777"] = [{"id": "E777", "idx": 0, "qty": 1, "basePrice": 1500}]
    _sync(client, demo)
    o = _orders(demo["shop_id"])["KC77777777"]
    created = o.created_at if o.created_at.tzinfo else o.created_at.replace(tzinfo=timezone.utc)
    assert created == day
    r = client.get(f"/v1/shops/{demo['shop_id']}/orders/{o.id}", headers=demo["headers"]).json()
    assert r["created_at"].startswith((day + timedelta(hours=5)).date().isoformat())
    assert r["created_at"].endswith("+05:00")


def test_order_that_disappears_from_kaspi_list_is_kept_unchanged(client, demo, kaspi_on, mock):
    """Характеристика: заказ пропал из списка Kaspi — у нас остаётся как был (решение — у владельца)."""
    _connect(client, demo)
    mock.generate(5, now=NOW(), days=5, state_cycle=["NEW"])
    _sync(client, demo)
    gone = mock.orders.pop(0)["id"]
    _sync(client, demo)
    o = _orders(demo["shop_id"])
    assert gone in o and o[gone].status == "pending"


# ---------- клиент: заголовки, повторы, таймауты, темп ----------

def _capture_transport(seen, status=200, body=None):
    def handler(request: httpx.Request):
        seen.append(request)
        return httpx.Response(status, json=body if body is not None else {"data": [], "meta": {"totalCount": 0}})
    return httpx.MockTransport(handler)


def test_client_sends_user_agent_accept_and_token_header():
    seen = []
    c = KaspiClient(VALID_TOKEN, transport=_capture_transport(seen), sleep=lambda s: None, min_interval=0)
    c.list_orders(since_ms=0, page=0, until_ms=DAY_MS)
    h = seen[0].headers
    assert h["user-agent"] == kaspi_client.USER_AGENT and not h["user-agent"].startswith("python-httpx")
    assert h["accept"] == "application/vnd.api+json"
    assert h[kaspi_client.AUTH_HEADER] == VALID_TOKEN
    q = seen[0].url.params
    assert q["page[size]"] == "100" and q["filter[orders][creationDate][$ge]"] == "0"
    assert q["filter[orders][creationDate][$le]"] == str(DAY_MS)


def test_timeouts_are_retried_then_reported_as_unavailable():
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("t", request=request)

    c = KaspiClient(VALID_TOKEN, transport=httpx.MockTransport(handler), sleep=lambda s: None, min_interval=0)
    with pytest.raises(KaspiUnavailable):
        c.list_orders(since_ms=0, page=0)
    assert len(calls) == kaspi_client.MAX_ATTEMPTS


def test_retry_after_header_is_respected_and_capped():
    sleeps = []
    m = MockKaspi(fail_script=[429])
    c = KaspiClient(VALID_TOKEN, transport=m.transport(), sleep=sleeps.append, min_interval=0)
    c.list_orders(since_ms=0, page=0, until_ms=DAY_MS)
    assert sleeps == [0]  # мок отдаёт Retry-After: 0
    c2 = KaspiClient(VALID_TOKEN, sleep=sleeps.append)
    sleeps.clear()
    c2._backoff(0, "3600")
    assert sleeps == [60]  # потолок 60 с


def test_min_interval_between_requests():
    sleeps = []
    m = MockKaspi()
    c = KaspiClient(VALID_TOKEN, transport=m.transport(), sleep=sleeps.append, clock=lambda: 100.0)
    c.list_orders(since_ms=0, page=0, until_ms=DAY_MS)
    c.list_orders(since_ms=0, page=0, until_ms=DAY_MS)
    assert sleeps == [kaspi_client.MIN_INTERVAL_SECONDS]  # второй запрос сразу за первым — пауза 0,25 с


@pytest.mark.xfail(strict=True, reason="QA-API-9: после последней неудачной попытки клиент всё равно спит (до 8 с лишнего ожидания)")
def test_no_sleep_after_the_last_attempt():
    sleeps = []
    m = MockKaspi(fail_script=[500] * 4)
    c = KaspiClient(VALID_TOKEN, transport=m.transport(), sleep=sleeps.append, min_interval=0)
    with pytest.raises(KaspiUnavailable):
        c.list_orders(since_ms=0, page=0)
    assert len(sleeps) == kaspi_client.MAX_ATTEMPTS - 1


def test_401_on_sync_marks_token_invalid_and_scheduler_skips_it(client, demo, kaspi_on, mock):
    _connect(client, demo)
    mock.token = "revoked-0000000000"
    assert _sync(client, demo).status_code == 422
    with DbSession(engine) as db:
        assert db.get(KaspiConnection, demo["shop_id"]).status == "token_invalid"
        assert kaspi_service.sync_due(db, NOW() + timedelta(hours=1)) == []


def test_scheduler_is_off_without_env(monkeypatch):
    from app import scheduler

    monkeypatch.delenv("SATTI_SCHEDULER", raising=False)
    assert scheduler.start_builtin_scheduler() is None


def test_nightly_reread_uses_almaty_clock():
    from app.scheduler import nightly_due

    t = datetime(2026, 12, 9, 21, 59, tzinfo=timezone.utc)  # 02:59 Алматы
    assert nightly_due(t, None) is False
    assert nightly_due(t + timedelta(minutes=1), None) is True  # 03:00 Алматы
    assert nightly_due(t + timedelta(minutes=1), (t + timedelta(hours=5, minutes=1)).date()) is False


# ---------- найденные ошибки ----------

def test_one_malformed_record_on_a_full_page_does_not_stop_first_stage(client, demo, kaspi_on, mock):
    _connect(client, demo)
    mock.generate(150, now=NOW(), days=10, state_cycle=["NEW"])
    mock.orders[5]["attributes"]["completionDate"] = "not-a-number"  # разбор этой записи падает → пропуск
    _sync(client, demo)
    assert len(_orders(demo["shop_id"])) == 149


def test_one_malformed_record_in_backfill_window_loses_orders_forever(client, demo, kaspi_on, mock):
    _connect(client, demo)
    # 150 заказов в одном окне догрузки [−20 дн.; −14 дн.)
    mock.generate(150, now=NOW() - timedelta(days=15), days=4, state_cycle=["COMPLETED"])
    mock.orders[5]["attributes"]["completionDate"] = "not-a-number"
    for _ in range(3):
        _sync(client, demo)
    with DbSession(engine) as db:
        assert db.get(KaspiConnection, demo["shop_id"]).backfill_done is True
    assert len(_orders(demo["shop_id"])) == 149


def test_price_feed_works_for_shop_without_recent_orders(client, demo, kaspi_on, mock):
    _connect(client, demo)
    # заказы только старше 14 дней (сезонный продавец) — или вообще нет заказов
    mock.generate(5, now=NOW() - timedelta(days=30), days=10, state_cycle=["COMPLETED"])
    assert _sync(client, demo).status_code == 200
    assert _import(client, demo, _seller_xml([("K0", "Товар 0", 1000)])).status_code == 200
    assert client.put(f"/v1/shops/{demo['shop_id']}/kaspi/stores", json={"store_ids": ["PP1"]},
                      headers=demo["headers"]).status_code == 200
    url = client.get(f"/v1/shops/{demo['shop_id']}/kaspi/connection", headers=demo["headers"]).json()["price_url"]
    assert client.get(url).status_code == 200


def test_same_product_in_two_entries_with_different_prices_keeps_revenue(client, demo, kaspi_on, mock):
    _connect(client, demo)
    created = int((NOW() - timedelta(days=2)).timestamp() * 1000)
    mock.orders.append({"id": "KC55555555", "type": "orders",
                        "attributes": {"state": "COMPLETED", "creationDate": created,
                                       "completionDate": created + 1000, "paymentMode": "PREPAID"}})
    mock.entries["KC55555555"] = [{"id": "E1", "idx": 0, "qty": 1, "basePrice": 1000},
                                  {"id": "E2", "idx": 0, "qty": 1, "basePrice": 1200}]
    _sync(client, demo)
    o = _orders(demo["shop_id"])["KC55555555"]
    with DbSession(engine) as db:
        items = db.scalars(select(OrderItem).where(OrderItem.order_id == o.id)).all()
        assert sum(i.qty * i.unit_price_minor for i in items) == 2200_00


@pytest.mark.xfail(strict=True, reason="QA-API-4: ключ не расшифровывается (сменили SATTI_KASPI_KEY) — планировщик "
                                       "пишет token_invalid в итог, но подключение остаётся active без last_error")
def test_token_decrypt_failure_is_visible_to_the_seller(client, demo, kaspi_on, mock):
    _connect(client, demo)
    with DbSession(engine) as db:
        conn = db.get(KaspiConnection, demo["shop_id"])
        conn.token_enc = "gAAAAA-broken-token"
        db.commit()
        done = kaspi_service.sync_due(db, NOW())
        assert done == [(demo["shop_id"], "token_invalid")]
        db.refresh(conn)
        assert conn.status == "token_invalid" or conn.last_error


def test_decrypt_failure_raises_auth_error():
    with pytest.raises(KaspiAuthError):
        kaspi_service.decrypt_token("not-a-fernet-token")


@pytest.mark.xfail(strict=True, reason="QA-API-5: sync_due берёт первые N подключений без сортировки; сбойные "
                                       "не двигают last_sync_at и навсегда занимают лимит — остальные магазины голодают")
def test_failing_connections_do_not_starve_others(client, demo, kaspi_on, mock, monkeypatch):
    from app.models import Shop

    _connect(client, demo)
    second = client.post("/v1/demo/session", headers={"X-Device-Id": "test-device-0002"}).json()
    with DbSession(engine) as db:
        # второе подключение — напрямую (у демо-магазина одно подключение)
        db.add(KaspiConnection(shop_id=second["shop_id"], seller_id="S-2", status="active", price_key="pk2",
                               token_enc=kaspi_service.encrypt_token(VALID_TOKEN), connected_at=NOW(),
                               backfill_done=True))
        db.commit()
        assert db.get(Shop, second["shop_id"]) is not None
    failing = demo["shop_id"]

    def client_for(conn):
        if conn.shop_id == failing:
            raise KaspiUnavailable("down")
        return KaspiClient(VALID_TOKEN, transport=mock.transport(), sleep=lambda s: None, min_interval=0)

    monkeypatch.setattr(kaspi_service, "client_for", client_for)
    with DbSession(engine) as db:
        seen = set()
        for i in range(3):
            seen |= {s for s, _ in kaspi_service.sync_due(db, NOW() + timedelta(minutes=20 * i), limit=1)}
        assert second["shop_id"] in seen


def test_non_json_200_from_kaspi_is_a_clean_502(demo, kaspi_on, monkeypatch):
    from fastapi.testclient import TestClient

    from app import api as api_module
    from app.main import app

    tc = TestClient(app, raise_server_exceptions=False)
    ok = MockKaspi()
    monkeypatch.setattr(api_module, "KaspiClient",
                        lambda token, **kw: KaspiClient(token, transport=ok.transport(), sleep=lambda s: None, min_interval=0))
    assert _connect(tc, demo).status_code == 201

    def html(request):
        return httpx.Response(200, content=b"<html>maintenance</html>", headers={"Content-Type": "text/html"})

    monkeypatch.setattr(kaspi_service, "client_for", lambda conn: KaspiClient(
        VALID_TOKEN, transport=httpx.MockTransport(html), sleep=lambda s: None, min_interval=0))
    r = tc.post(f"/v1/shops/{demo['shop_id']}/kaspi/sync", headers=demo["headers"])
    # исправление QA-API-6: не-JSON — временная недоступность Kaspi (с повтором), ответ 503 kaspi_unavailable
    assert r.status_code in (502, 503) and r.json()["error"]["code"] == "kaspi_unavailable", r.text


@pytest.mark.xfail(strict=True, reason="QA-API-7: basePrice с дробной частью округляется банковским round() "
                                       "(0,5 → к чётному), а правило денег — ROUND_HALF_UP")
def test_base_price_rounding_is_half_up():
    e = parse_entry({"id": "e", "attributes": {"quantity": 1, "basePrice": 100.5}})
    assert e.unit_price == 101


def test_fractional_quantity_is_truncated_characterization():
    """Характеристика: весовой товар (unitType MEASURABLE, quantity 1.5) — количество обрезается до 1.
    Требует решения владельца (см. отчёт)."""
    e = parse_entry({"id": "e", "attributes": {"quantity": 1.5, "basePrice": 1000, "unitType": "MEASURABLE"}})
    assert e.qty == 1
    with pytest.raises(ValueError):
        parse_entry({"id": "e", "attributes": {"quantity": "1.5", "basePrice": 1000}})


def test_ping_failure_on_connect_saves_nothing(client, demo, kaspi_on, mock):
    mock.fail_script = [500] * 4
    r = _connect(client, demo)
    assert r.status_code == 503 and r.json()["error"]["code"] == "kaspi_unavailable"
    with DbSession(engine) as db:
        assert db.get(KaspiConnection, demo["shop_id"]) is None


def test_token_never_appears_in_logs(client, demo, kaspi_on, mock, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    _connect(client, demo)
    mock.generate(10, now=NOW(), days=5)
    _sync(client, demo)
    mock.fail_script = [400]
    _sync(client, demo)
    assert VALID_TOKEN not in caplog.text
    assert json.dumps(VALID_TOKEN) not in caplog.text


@pytest.mark.xfail(strict=True, reason="QA-API-15: в БД нет уникальности (shop_id, number) у заказов — защита от "
                                       "дублей только блокировкой в памяти процесса; при 2+ процессах/серверах — дубли")
def test_order_number_is_unique_per_shop_in_db(demo):
    from sqlalchemy.exc import IntegrityError

    with DbSession(engine) as db:
        t = NOW()
        db.add(Order(shop_id=demo["shop_id"], number="DUP1", status="pending", created_at=t))
        db.add(Order(shop_id=demo["shop_id"], number="DUP1", status="pending", created_at=t))
        with pytest.raises(IntegrityError):
            db.commit()
