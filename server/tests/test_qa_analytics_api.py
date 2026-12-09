"""QA-аудит (10.12.2026): аналитика через API — период, часы, кэш отчётов, время заказа в часовом поясе магазина.

Свои данные кладутся в демо-магазин в марте 2025 года (демо-данные — последние месяцы), периоды — свои.
Баги — xfail(strict=True) с номером QA-AN-n (QA_AUDIT/ANALYTICS_AUDIT.md).
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest
from sqlalchemy.orm import Session as DbSession

from app import api as api_module
from app import reportcache
from app.db import engine
from app.models import CommissionPreset, Order, OrderItem, Product

UTC = timezone.utc


def _seed(shop_id: str) -> str:
    with DbSession(engine) as db:
        p = Product(shop_id=shop_id, sku="QA-AN-1", name="QA товар аналитики", category="QA-категория")
        db.add(p)
        db.flush()
        db.add(CommissionPreset(shop_id=shop_id, category="QA-категория", rate_bp=1_000, source="manual"))
        # создан 09.03.2025 20:00 UTC = 10.03 01:00 по Алматы; выдан 10.03 10:00 по Алматы
        o1 = Order(shop_id=shop_id, number="QA-1", status="completed",
                   created_at=datetime(2025, 3, 9, 20, 0, tzinfo=UTC), completed_at=datetime(2025, 3, 10, 5, 0, tzinfo=UTC))
        o2 = Order(shop_id=shop_id, number="QA-2", status="cancelled",
                   created_at=datetime(2025, 3, 10, 18, 0, tzinfo=UTC))  # 23:00 10.03 по Алматы
        o3 = Order(shop_id=shop_id, number="QA-3", status="completed",  # 00:00 11.03 по Алматы — другой день
                   created_at=datetime(2025, 3, 10, 19, 0, tzinfo=UTC), completed_at=datetime(2025, 3, 10, 19, 0, tzinfo=UTC))
        db.add_all([o1, o2, o3])
        db.flush()
        db.add_all([
            OrderItem(order_id=o1.id, shop_id=shop_id, product_id=p.id, qty=2, unit_price_minor=1_000_000,
                      buyer_delivery_minor=0),
            OrderItem(order_id=o2.id, shop_id=shop_id, product_id=p.id, qty=1, unit_price_minor=500_000,
                      buyer_delivery_minor=0),
            OrderItem(order_id=o3.id, shop_id=shop_id, product_id=p.id, qty=1, unit_price_minor=700_000,
                      buyer_delivery_minor=0),
        ])
        db.commit()
        pid = p.id
    reportcache.invalidate(shop_id)
    return pid


DAY = "2025-03-10..2025-03-10"


def test_custom_day_period_uses_almaty_day_boundaries(client, demo):
    _seed(demo["shop_id"])
    s, h = demo["shop_id"], demo["headers"]
    ov = client.get(f"/v1/shops/{s}/overview", params={"period": DAY}, headers=h).json()
    assert ov["period"] == {"from": "2025-03-10", "to": "2025-03-10"}
    assert ov["comparison_period"] == {"from": "2025-03-09", "to": "2025-03-09"}
    assert ov["kpi"]["net_sales_minor"] == 2_000_000  # QA-3 выдан в 00:00 11.03 по Алматы — не в этом дне
    assert ov["kpi"]["orders_count"] == 2  # QA-1 (создан 01:00 10.03) и QA-2 (23:00 10.03)
    assert ov["kpi"]["returns_cancels_count"] == 1
    assert ov["kpi"]["coverage_bp"] == 0  # себестоимости нет — покрытие 0, прибыль не выдумана
    nxt = client.get(f"/v1/shops/{s}/overview", params={"period": "2025-03-11..2025-03-11"}, headers=h).json()
    assert nxt["kpi"]["net_sales_minor"] == 700_000 and nxt["kpi"]["orders_count"] == 1


def test_orders_list_filters_by_local_created_day(client, demo):
    _seed(demo["shop_id"])
    s, h = demo["shop_id"], demo["headers"]
    got = client.get(f"/v1/shops/{s}/orders", params={"period": DAY}, headers=h).json()
    assert sorted(i["number"] for i in got["items"]) == ["QA-1", "QA-2"]


@pytest.mark.xfail(
    condition=engine.url.get_backend_name() == "sqlite" and time.localtime().tm_gmtoff != 0, strict=True,
    reason="QA-AN-5: на SQLite время заказа читается без пояса, а _order_summary/order_detail делают "
           "naive.astimezone() — берётся пояс компьютера, а не UTC; время и день заказа в списке сдвинуты")
def test_order_created_at_is_shown_in_shop_timezone(client, demo):
    _seed(demo["shop_id"])
    s, h = demo["shop_id"], demo["headers"]
    got = client.get(f"/v1/shops/{s}/orders", params={"period": DAY}, headers=h).json()
    qa1 = next(i for i in got["items"] if i["number"] == "QA-1")
    assert qa1["created_at"].startswith("2025-03-10T01:00:00"), qa1["created_at"]


def test_products_and_breakdown_agree_with_overview_after_cost_and_cache_is_invalidated(client, demo, monkeypatch):
    pid = _seed(demo["shop_id"])
    s, h = demo["shop_id"], demo["headers"]
    monkeypatch.setattr(api_module, "_now", lambda: datetime(2026, 12, 10, 6, 0, tzinfo=UTC))  # одна минута кэша
    before = client.get(f"/v1/shops/{s}/profit-breakdown", params={"period": DAY}, headers=h).json()
    assert before["net_sales_all_minor"] == 2_000_000 and before["coverage_bp"] == 0
    r = client.post(f"/v1/shops/{s}/products/{pid}/cost-versions", headers=h,
                    json={"purchase": "3000", "apply_to_history": True})
    assert r.status_code == 201, r.text
    after = client.get(f"/v1/shops/{s}/profit-breakdown", params={"period": DAY}, headers=h).json()
    steps = {x["key"]: x["minor"] for x in after["steps"]}
    # 2 × 10 000 ₸ − 2 × 3 000 ₸ − 10 % комиссии = 12 000 ₸
    assert steps["product_profit"] == 1_200_000
    assert after["coverage_bp"] == 10_000
    products = client.get(f"/v1/shops/{s}/products", params={"period": DAY, "limit": 50}, headers=h).json()
    mine = next(i for i in products["items"] if i["product_id"] == pid)
    assert mine["net_sales_minor"] == 2_000_000 and mine["sold_qty"] == 2 and mine["profit_minor"] == 1_200_000
    # сумма по товарам = итогу (все страницы)
    total, cursor = 0, None
    while True:
        params = {"period": DAY, "limit": 50, **({"cursor": cursor} if cursor else {})}
        page = client.get(f"/v1/shops/{s}/products", params=params, headers=h).json()
        total += sum(i["net_sales_minor"] for i in page["items"])
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert total == after["net_sales_all_minor"]
    detail = client.get(f"/v1/shops/{s}/products/{pid}", params={"period": DAY}, headers=h).json()
    assert detail["economics"]["profit_per_unit_minor"] == 600_000


def test_period_validation_errors_are_422(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    for bad in ("2027-02-29..2027-03-01", "2025-03-02..2025-03-01", "abc", "2025-01-01..2026-06-01", "all"):
        r = client.get(f"/v1/shops/{s}/overview", params={"period": bad}, headers=h)
        assert r.status_code == 422, (bad, r.status_code)


@pytest.mark.xfail(strict=True, reason="QA-AN-1: период в API считается от настоящих часов (resolve без now), "
                                       "а не от подменяемого api._now: «сегодня» не совпадает с data_as_of")
def test_preset_period_uses_injectable_clock(client, demo, monkeypatch):
    s, h = demo["shop_id"], demo["headers"]
    monkeypatch.setattr(api_module, "_now", lambda: datetime(2025, 2, 28, 19, 30, tzinfo=UTC))  # 00:30 01.03.2025
    ov = client.get(f"/v1/shops/{s}/overview", params={"period": "today"}, headers=h).json()
    assert ov["period"] == {"from": "2025-03-01", "to": "2025-03-01"}
    assert ov["is_today_in_period"] is True


@pytest.mark.xfail(strict=True, reason="QA-AN-2: сервер принимает свой период с датами в будущем (200 вместо 422)")
def test_future_custom_period_rejected_by_api(client, demo):
    s, h = demo["shop_id"], demo["headers"]
    r = client.get(f"/v1/shops/{s}/overview", params={"period": "2030-01-01..2030-01-07"}, headers=h)
    assert r.status_code == 422
