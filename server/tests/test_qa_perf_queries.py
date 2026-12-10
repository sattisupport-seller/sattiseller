"""QA-PERF (аудит производительности 10.12.2026): сторожа числа SQL-запросов.

Число запросов эндпоинта не должно расти с числом заказов/товаров магазина (иначе N+1).
Тесты, которые сейчас фиксируют реальную проблему, помечены xfail(strict=True) с номером находки QA-PERF-n
(см. QA_AUDIT/PERFORMANCE_AUDIT.md). После исправления xfail нужно снять.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session as DbSession

from app import reportcache
from app.auth import issue_tokens
from app.db import engine
from app.models import (Order, OrderItem, Product, ProductCostVersion, ProductStock, ReturnEvent, Shop,
                        StockMovement, User)


def _shop(n_orders: int, n_products: int = 5) -> tuple[str, dict]:
    now = datetime.now(timezone.utc)
    with DbSession(engine) as db:
        user = User(email=f"qa-perf-{uuid.uuid4().hex[:8]}@example.invalid", age_confirmed_at=now)
        db.add(user)
        db.flush()
        shop = Shop(owner_user_id=user.id, name="QA PERF", timezone="Asia/Almaty", language="ru")
        db.add(shop)
        db.flush()
        products = [Product(shop_id=shop.id, sku=f"S{i}", name=f"Товар {i}") for i in range(n_products)]
        db.add_all(products)
        db.flush()
        for p in products:
            db.add(ProductCostVersion(shop_id=shop.id, product_id=p.id, purchase_minor=100_000))
            db.add(ProductStock(shop_id=shop.id, product_id=p.id, qty=100, updated_at=now - timedelta(days=60)))
            db.add(StockMovement(shop_id=shop.id, product_id=p.id, kind="inventory", qty=100,
                                 occurred_at=now - timedelta(days=60)))
        for n in range(n_orders):
            created = now - timedelta(days=n % 25, hours=1)
            o = Order(shop_id=shop.id, number=f"Q{n}", status="completed", created_at=created, completed_at=created)
            db.add(o)
            db.flush()
            it = OrderItem(order_id=o.id, shop_id=shop.id, product_id=products[n % n_products].id, qty=1,
                           unit_price_minor=300_000)
            db.add(it)
            db.flush()
            if n % 5 == 0:
                db.add(ReturnEvent(item_id=it.id, shop_id=shop.id, returned_qty=1, confirmed_at=created,
                                   refund_minor=300_000, goods_sellable=True))
        tokens = issue_tokens(db, user_id=user.id)
        db.commit()
        return shop.id, {"Authorization": f"Bearer {tokens['access_token']}"}


def _queries(client, url: str, headers: dict) -> int:
    reportcache.clear()  # холодный кэш: считаем полный путь запроса
    count = {"n": 0}

    def _count(*_a, **_k):  # noqa: ANN001
        count["n"] += 1

    event.listen(engine, "before_cursor_execute", _count)
    try:
        r = client.get(url, headers=headers)
    finally:
        event.remove(engine, "before_cursor_execute", _count)
    assert r.status_code == 200, r.text
    return count["n"]


SCREENS = [
    "/v1/shops/{s}/overview?period=30d",
    "/v1/shops/{s}/profit-breakdown?period=30d",
    "/v1/shops/{s}/money",
    "/v1/shops/{s}/orders?period=30d",
    "/v1/shops/{s}/products?period=30d",
    "/v1/shops/{s}/products/missing-costs",
    "/v1/shops/{s}/stock",
    "/v1/shops/{s}/exports/profit.xlsx?period=30d",
]


@pytest.mark.parametrize("path", SCREENS)
def test_screen_query_count_does_not_grow_with_orders(client, path):
    """Основные экраны читают данные магазина пачками: число запросов одинаково для 5 и 60 заказов."""
    small_id, small_h = _shop(5)
    big_id, big_h = _shop(60)
    small = _queries(client, path.format(s=small_id), small_h)
    big = _queries(client, path.format(s=big_id), big_h)
    assert big <= small + 2, f"{path}: {small} запросов на 5 заказов, {big} на 60 — похоже на N+1"


@pytest.mark.xfail(strict=True, reason="QA-PERF-4: /me/export (_shop_workbook) читает позиции и возвраты "
                                      "ленивой загрузкой по каждому заказу и позиции — N+1")
def test_user_export_query_count_does_not_grow_with_orders(client):
    _small_id, small_h = _shop(5)
    _big_id, big_h = _shop(60)
    small = _queries(client, "/v1/me/export", small_h)
    big = _queries(client, "/v1/me/export", big_h)
    assert big <= small + 2, f"/me/export: {small} запросов на 5 заказов, {big} на 60"
