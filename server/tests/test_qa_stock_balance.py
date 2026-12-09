"""QA-аудит (10.12.2026): склад — остаток, журнал движений, отмены/возвраты, приход, уведомления, кэш, гонки.

Модель (stock.py, К-1 от 22.11): остаток = последняя инвентаризация + приходы позже неё − продажи с её момента
(кроме отмен) − «едет обратно» (отмена после передачи в доставку) + «забрал, годен» + годные возвраты с её момента.
Ожидаемые числа считаются здесь вручную. Баги — xfail(strict=True) с номером QA-WH-n (QA_AUDIT/WAREHOUSE_AUDIT.md).
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import api as api_module
from app.db import engine
from app.main import app
from app.models import Order, OrderItem, Product, ProductStock, ReturnEvent, Shop, StockMovement
from app.stock import stock_states

UTC = timezone.utc
T0 = datetime(2026, 11, 1, 6, 0, tzinfo=UTC)  # инвентаризация


def _product(shop_id: str, sku: str = "QA-WH-1") -> str:
    with DbSession(engine) as db:
        p = Product(shop_id=shop_id, sku=sku, name=f"QA склад {sku}", category="QA-склад")
        db.add(p)
        db.commit()
        return p.id


def _inventory(shop_id, pid, qty, at=T0, example=False, with_row=True):
    with DbSession(engine) as db:
        db.add(StockMovement(shop_id=shop_id, product_id=pid, kind="inventory", qty=qty, occurred_at=at,
                             created_at=at, example=example))
        if with_row:
            row = db.scalar(select(ProductStock).where(ProductStock.product_id == pid))
            if row is None:
                db.add(ProductStock(shop_id=shop_id, product_id=pid, qty=qty, updated_at=at))
            else:
                row.qty, row.updated_at = qty, at
        db.commit()


def _order(shop_id, pid, qty, created, status="completed", in_delivery=None, returns=()):
    """returns: [(qty, confirmed_at, sellable)]"""
    with DbSession(engine) as db:
        o = Order(shop_id=shop_id, number=f"WH-{created:%m%d%H%M%S}-{qty}-{status}", status=status, created_at=created,
                  completed_at=created + timedelta(hours=2) if status != "cancelled" else None,
                  in_delivery_at=in_delivery)
        db.add(o)
        db.flush()
        it = OrderItem(order_id=o.id, shop_id=shop_id, product_id=pid, qty=qty, unit_price_minor=1_000_000,
                       buyer_delivery_minor=0)
        db.add(it)
        db.flush()
        for rq, at, sellable in returns:
            db.add(ReturnEvent(item_id=it.id, shop_id=shop_id, returned_qty=rq, confirmed_at=at,
                               refund_minor=1_000_000 * rq, commission_returned_minor=0, delivery_returned_minor=0,
                               reverse_delivery_minor=0, goods_sellable=sellable))
        db.commit()
        return o.id


def _state(shop_id, pid, now=None):
    with DbSession(engine) as db:
        return stock_states(db, db.get(Shop, shop_id), now).get(pid)


def _get(client, demo, pid):
    return client.get(f"/v1/shops/{demo['shop_id']}/products/{pid}/stock", headers=demo["headers"]).json()


def _d(day, hour=6):
    return datetime(2026, 11, day, hour, 0, tzinfo=UTC)


# ---------- 1. Формула остатка: полный сценарий ----------

def test_balance_formula_full_scenario(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    _order(s, pid, 4, datetime(2026, 10, 30, tzinfo=UTC), "partial_return",  # до инвентаризации — не продажа «после»
           returns=[(1, _d(9), True)])  # но годный возврат после инвентаризации — +1
    _inventory(s, pid, 10)
    r = client.post(f"/v1/shops/{s}/products/{pid}/stock/receipt", headers=h,
                    json={"qty": 5, "occurred_at": _d(2).isoformat()})
    assert r.status_code == 200, r.text
    _order(s, pid, 3, _d(3))                                         # продажа −3
    _order(s, pid, 2, _d(4), "cancelled")                            # отмена до передачи — 0
    _order(s, pid, 1, _d(5), "cancelled", in_delivery=_d(5, 7))      # отмена после передачи — едет обратно −1
    _order(s, pid, 2, _d(6), "partial_return", returns=[(1, _d(8), True)])    # −2 +1
    _order(s, pid, 2, _d(6, 8), "partial_return", returns=[(1, _d(8), False)])  # −2, брак
    _order(s, pid, 1, _d(7), "returned", returns=[(1, _d(10), None)])         # −1, ждёт подтверждения годности
    st = _get(client, demo, pid)
    # 10 + 5 − (3 + 2 + 2 + 1) − 1 + (1 + 1) = 8
    assert (st["current"], st["baseQty"], st["soldSince"], st["returnedSince"]) == (8, 10, 8, 2)
    assert (st["pendingReturns"], st["returning"], st["forSale"], st["level"]) == (1, 1, 8, "t10")

    # продавец забрал отменённый товар в пункте приёма: больше, чем едет, нельзя
    bad = client.post(f"/v1/shops/{s}/products/{pid}/stock/picked-up", headers=h, json={"qty": 2, "sellable": True})
    assert bad.status_code == 422
    ok = client.post(f"/v1/shops/{s}/products/{pid}/stock/picked-up", headers=h, json={"qty": 1, "sellable": True})
    assert ok.json() == {"current": 9, "returning": 0}
    # подтверждение годности ожидающего возврата: +1
    c = client.post(f"/v1/shops/{s}/products/{pid}/stock/returns", headers=h, json={"sellable": True})
    assert c.json()["confirmed"] == 1
    assert _get(client, demo, pid)["current"] == 10


def test_picked_up_defect_does_not_return_to_stock(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    _inventory(s, pid, 5)
    _order(s, pid, 2, _d(3), "cancelled", in_delivery=_d(3, 7))
    assert (_get(client, demo, pid)["current"], _get(client, demo, pid)["returning"]) == (3, 2)
    client.post(f"/v1/shops/{s}/products/{pid}/stock/picked-up", headers=h, json={"qty": 2, "sellable": False})
    st = _get(client, demo, pid)
    assert (st["current"], st["returning"]) == (3, 0)
    again = client.post(f"/v1/shops/{s}/products/{pid}/stock/picked-up", headers=h, json={"qty": 1, "sellable": True})
    assert again.status_code == 409


def test_cancellation_restores_stock_and_open_order_reserves_it(client, demo):
    s = demo["shop_id"]
    pid = _product(s)
    _inventory(s, pid, 6)
    oid = _order(s, pid, 2, _d(3), "in_progress")
    assert _get(client, demo, pid)["current"] == 4  # открытый заказ уже уменьшает остаток
    with DbSession(engine) as db:
        db.get(Order, oid).status = "cancelled"
        db.commit()
    assert _get(client, demo, pid)["current"] == 6


def test_new_inventory_resets_base_and_ignores_older_moves(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    _inventory(s, pid, 10)
    _order(s, pid, 3, _d(3))
    client.post(f"/v1/shops/{s}/products/{pid}/stock/receipt", headers=h, json={"qty": 4, "occurred_at": _d(4).isoformat()})
    assert _get(client, demo, pid)["current"] == 11
    r = client.put(f"/v1/shops/{s}/products/{pid}/stock", headers=h, json={"qty": 7})  # пересчёт «сейчас»
    assert r.status_code == 200
    st = _get(client, demo, pid)
    assert (st["current"], st["soldSince"], st["baseQty"]) == (7, 0, 7)
    # приход задним числом (раньше пересчёта) не прибавляется — он уже в пересчёте
    client.post(f"/v1/shops/{s}/products/{pid}/stock/receipt", headers=h, json={"qty": 9, "occurred_at": _d(20).isoformat()})
    assert _get(client, demo, pid)["current"] == 7


def test_receipt_rules_future_and_without_inventory(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    r = client.post(f"/v1/shops/{s}/products/{pid}/stock/receipt", headers=h, json={"qty": 3})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stock_not_counted"
    _inventory(s, pid, 1)
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    r = client.post(f"/v1/shops/{s}/products/{pid}/stock/receipt", headers=h, json={"qty": 3, "occurred_at": future})
    assert r.status_code == 422
    for bad in (0, -1, 10_000_001):
        assert client.post(f"/v1/shops/{s}/products/{pid}/stock/receipt", headers=h,
                           json={"qty": bad}).status_code == 422
    assert client.put(f"/v1/shops/{s}/products/{pid}/stock", headers=h, json={"qty": -1}).status_code == 422


def test_tie_at_inventory_instant_documented(client, demo):
    """Документирует поведение: продажа в ту же микросекунду, что инвентаризация, вычитается (>=),
    а приход в ту же микросекунду — нет (>). См. «Требует решения владельца»."""
    s = demo["shop_id"]
    pid = _product(s)
    _inventory(s, pid, 10)
    with DbSession(engine) as db:
        db.add(StockMovement(shop_id=s, product_id=pid, kind="receipt", qty=5, occurred_at=T0, created_at=T0))
        db.commit()
    _order(s, pid, 1, T0)
    assert _get(client, demo, pid)["current"] == 9


def test_negative_stock_is_kept_and_marked_out(client, demo):
    s = demo["shop_id"]
    pid = _product(s)
    _inventory(s, pid, 1)
    _order(s, pid, 3, _d(3))
    st = _get(client, demo, pid)
    assert (st["current"], st["level"], st["forSale"], st["daysLeft"]) == (-2, "out", 0, 0)


def test_sales_speed_and_days_left_with_injected_now(client, demo):
    s = demo["shop_id"]
    pid = _product(s)
    _inventory(s, pid, 100)
    now = datetime(2026, 11, 20, 6, 0, tzinfo=UTC)
    for i in range(14):  # 14 шт. за 14 дней до now
        _order(s, pid, 1, now - timedelta(days=i, hours=1))
    _order(s, pid, 5, now - timedelta(days=15))  # вне окна 14 дней
    st = _state(s, pid, now)
    assert st.current == 100 - 19
    assert st.avg_daily == 1.0 and st.days_left == 81


def test_buffer_and_for_sale_and_delist_preview(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    _inventory(s, pid, 3)
    r = client.put(f"/v1/shops/{s}/products/{pid}/stock/buffer", headers=h, json={"buffer": 5})
    assert r.json() == {"buffer": 5, "forSale": 0, "current": 3}
    prev = client.get(f"/v1/shops/{s}/stock/delist-preview", headers=h).json()
    assert any(i["productId"] == pid and i["reason"] == "out_of_stock" for i in prev["items"])
    r = client.put(f"/v1/shops/{s}/products/{pid}/stock/buffer", headers=h, json={"buffer": 1})
    assert r.json()["forSale"] == 2


def test_delist_requires_zero_and_confirmation(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    _inventory(s, pid, 1)
    assert client.post(f"/v1/shops/{s}/products/{pid}/stock/delist", headers=h, json={"confirm": True}).status_code == 409
    _order(s, pid, 1, _d(3))
    assert client.post(f"/v1/shops/{s}/products/{pid}/stock/delist", headers=h, json={"confirm": False}).status_code == 422
    assert client.post(f"/v1/shops/{s}/products/{pid}/stock/delist", headers=h, json={"confirm": True}).json() == {"delisted": True}


@pytest.mark.xfail(strict=True, reason="QA-WH-1: снятие с продажи товара, остаток которого ведётся только по журналу "
                                       "(пример презентации, нет строки product_stocks) — 500 (row is None)")
def test_delist_of_journal_only_product_does_not_crash(demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    _inventory(s, pid, 0, example=True, with_row=False)  # так ставит пример presentation.apply_examples
    raw = TestClient(app, raise_server_exceptions=False)
    r = raw.post(f"/v1/shops/{s}/products/{pid}/stock/delist", headers=h, json={"confirm": True})
    assert r.status_code == 200, r.status_code


@pytest.mark.xfail(strict=True, reason="QA-WH-2: StockState.example никогда не заполняется — в карточке товара "
                                       "price_guard.stock.example всегда false, хотя список «Остатки» пишет «пример»")
def test_example_flag_in_product_card_matches_stock_list(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    _inventory(s, pid, 4, example=True, with_row=False)
    listed = next(i for i in client.get(f"/v1/shops/{s}/stock", headers=h).json()["items"] if i["productId"] == pid)
    assert listed["example"] is True
    card = client.get(f"/v1/shops/{s}/products/{pid}", headers=h).json()
    assert card["price_guard"]["stock"]["example"] is True


# ---------- 2. Уведомления о низком остатке ----------

def test_alert_once_per_threshold_on_decrease(client, demo, monkeypatch):
    calls = []
    monkeypatch.setattr(api_module, "stock_push_mock", lambda shop, st: calls.append((st.product_id, st.level)))
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    client.put(f"/v1/shops/{s}/products/{pid}/stock", headers=h, json={"qty": 11})
    client.get(f"/v1/shops/{s}/stock/alerts", headers=h)
    assert [c for c in calls if c[0] == pid] == []
    _order(s, pid, 2, datetime.now(UTC))  # 9 → t10
    client.get(f"/v1/shops/{s}/stock/alerts", headers=h)
    client.get(f"/v1/shops/{s}/stock/alerts", headers=h)
    _order(s, pid, 5, datetime.now(UTC))  # 4 → t5
    client.get(f"/v1/shops/{s}/stock/alerts", headers=h)
    _order(s, pid, 4, datetime.now(UTC))  # 0 → out
    out = client.get(f"/v1/shops/{s}/stock/alerts", headers=h).json()
    assert [c[1] for c in calls if c[0] == pid] == ["t10", "t5", "out"]
    assert any(i["productId"] == pid and i["level"] == "out" for i in out["items"])


@pytest.mark.xfail(strict=True, reason="QA-WH-3: уведомление приходит и при ПОВЫШЕНИИ остатка (4 → 8 шт. после прихода: "
                                       "«осталось 10 шт. или меньше»), хотя по ТЗ — только при понижении до порога")
def test_no_alert_when_stock_goes_up_between_thresholds(client, demo, monkeypatch):
    calls = []
    monkeypatch.setattr(api_module, "stock_push_mock", lambda shop, st: calls.append((st.product_id, st.level)))
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    client.put(f"/v1/shops/{s}/products/{pid}/stock", headers=h, json={"qty": 4})
    client.get(f"/v1/shops/{s}/stock/alerts", headers=h)
    client.post(f"/v1/shops/{s}/products/{pid}/stock/receipt", headers=h, json={"qty": 4})  # 8 шт.
    client.get(f"/v1/shops/{s}/stock/alerts", headers=h)
    assert [c[1] for c in calls if c[0] == pid] == ["t5"]


# ---------- 3. Кэш отчётов после записи склада ----------

@pytest.mark.xfail(strict=True, reason="QA-WH-4: приход/буфер/снятие не сбрасывают кэш отчётов — «Защита от отмен» "
                                       "на /money до минуты показывает старый остаток")
def test_money_insights_see_receipt_immediately(client, demo, monkeypatch):
    s, h = demo["shop_id"], demo["headers"]
    monkeypatch.setattr(api_module, "_now", lambda: datetime(2026, 12, 10, 6, 0, tzinfo=UTC))
    pid = _product(s)
    m0 = client.get(f"/v1/shops/{s}/money", headers=h).json()["cancel_protection"]["protected_count"]
    client.put(f"/v1/shops/{s}/products/{pid}/stock", headers=h, json={"qty": 0})  # сбрасывает кэш
    m1 = client.get(f"/v1/shops/{s}/money", headers=h).json()["cancel_protection"]["protected_count"]
    assert m1 == m0 + 1
    client.post(f"/v1/shops/{s}/products/{pid}/stock/receipt", headers=h, json={"qty": 5})
    m2 = client.get(f"/v1/shops/{s}/money", headers=h).json()["cancel_protection"]["protected_count"]
    assert m2 == m0, (m0, m1, m2)


def test_inventory_put_invalidates_not_configured_count(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    assert client.post(f"/v1/shops/{s}/products/{pid}/cost-versions", headers=h, json={"purchase": "500"}).status_code == 201
    missing = client.get(f"/v1/shops/{s}/products/missing-costs", headers=h).json()["items"]
    row = next(i for i in missing if i["product_id"] == pid)
    assert row["needs_stock"] is True and row["needs_cost"] is False
    n1 = client.get(f"/v1/shops/{s}/overview", headers=h).json()["attention"]["not_configured_count"]
    client.put(f"/v1/shops/{s}/products/{pid}/stock", headers=h, json={"qty": 3})
    missing = client.get(f"/v1/shops/{s}/products/missing-costs", headers=h).json()["items"]
    assert all(i["product_id"] != pid for i in missing)
    assert client.get(f"/v1/shops/{s}/overview", headers=h).json()["attention"]["not_configured_count"] == n1 - 1


# ---------- 4. Импорт / массовый ввод остатков ----------

def test_bulk_stock_entry_records_inventory_last_wins(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    a, b = _product(s, "QA-WH-A"), _product(s, "QA-WH-B")
    r = client.post(f"/v1/shops/{s}/cost-versions/bulk", headers=h, json={"items": [
        {"product_id": a, "stock_qty": 12}, {"product_id": b, "stock_qty": 0, "purchase": "100"},
        {"product_id": a, "stock_qty": 7}]})
    assert r.status_code == 200, r.text
    assert _get(client, demo, a)["current"] == 7
    assert _get(client, demo, b)["current"] == 0 and _get(client, demo, b)["level"] == "out"
    bad = client.post(f"/v1/shops/{s}/cost-versions/bulk", headers=h, json={"items": [{"product_id": a}]})
    assert bad.status_code == 422


def test_cost_form_with_stock_qty_records_inventory(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    r = client.post(f"/v1/shops/{s}/products/{pid}/cost-versions", headers=h, json={"purchase": "500", "stock_qty": 9})
    assert r.status_code == 201
    assert _get(client, demo, pid)["current"] == 9


# ---------- 5. Одновременные записи ----------

def test_concurrent_receipts_are_all_counted(demo):
    s, h = demo["shop_id"], demo["headers"]
    pid = _product(s)
    _inventory(s, pid, 0)
    errors: list = []

    def worker():
        c = TestClient(app)
        for _ in range(5):
            r = c.post(f"/v1/shops/{s}/products/{pid}/stock/receipt", headers=h, json={"qty": 1})
            if r.status_code != 200:
                errors.append(r.status_code)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with DbSession(engine) as db:
        n = len(db.scalars(select(StockMovement).where(StockMovement.product_id == pid,
                                                       StockMovement.kind == "receipt")).all())
    st = _state(s, pid)
    assert st.current == n == 20 - len(errors)
    assert errors == []
