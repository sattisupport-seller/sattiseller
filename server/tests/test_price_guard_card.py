"""Этап 2: «Я плательщик НДС», минимальная цена без убытка, подсказка о пороге доставки Kaspi, буфер автоснятия и
складской остаток — одинаково на «Обзоре» (/money), в карточке товара (price_guard) и на «Остатках» (/stock).
Формулы не новые (insights._price_guard → kaspi_tariffs); тест проверяет, что экраны берут одни и те же цифры."""

from datetime import datetime, timezone

from tests.test_stock_flow import _pid, _set_baseline, _sold_since


def _money(client, demo):
    r = client.get(f"/v1/shops/{demo['shop_id']}/money", headers=demo["headers"])
    assert r.status_code == 200, r.text
    return r.json()


def _card(client, demo, pid):
    r = client.get(f"/v1/shops/{demo['shop_id']}/products/{pid}", headers=demo["headers"])
    assert r.status_code == 200, r.text
    return r.json()["price_guard"]


def _same_as_overview(client, demo):
    m = _money(client, demo)
    assert m["leaks"]["items"], "в демо должны быть товары с утечкой маржи"
    for item in m["leaks"]["items"]:
        g = _card(client, demo, item["product_id"])
        assert g["vat_payer"] == m["vat_payer"]
        assert g["period"] == m["period"]
        assert g["min_price_minor"] == item["min_price_minor"]
        assert g["avg_price_minor"] == item["avg_price_minor"]
        assert g["worst_rate_bp"] == item["worst_rate_bp"]
    for h in m["threshold_hints"]:
        g = _card(client, demo, h["product_id"])
        assert g["threshold_hint"] == {"threshold_tenge": h["threshold_tenge"],
                                       "suggested_price_minor": h["suggested_price_minor"],
                                       "gain_per_order_minor": h["gain_per_order_minor"]}
    return m


def test_card_min_price_and_threshold_equal_overview(client, demo):
    _same_as_overview(client, demo)


def test_vat_toggle_changes_card_and_overview_together(client, demo):
    before = _same_as_overview(client, demo)
    r = client.patch(f"/v1/shops/{demo['shop_id']}", json={"vat_payer": True}, headers=demo["headers"])
    assert r.status_code == 200, r.text
    after = _same_as_overview(client, demo)  # после переключения экраны снова совпадают
    assert after["vat_payer"] is True and before["vat_payer"] is False
    pid = after["leaks"]["items"][0]["product_id"]
    old = {i["product_id"]: i["min_price_minor"] for i in before["leaks"]["items"]}
    if pid in old:
        assert _card(client, demo, pid)["min_price_minor"] != old[pid]


def test_card_without_sales_has_no_min_price_but_has_vat_flag(client, demo):
    from sqlalchemy import select
    from sqlalchemy.orm import Session as DbSession

    from app.db import engine
    from app.models import Product

    with DbSession(engine) as db:
        p = Product(shop_id=demo["shop_id"], sku="NEW-NO-SALES", name="Новый без продаж", category="основная")
        db.add(p)
        db.commit()
        pid = db.scalar(select(Product.id).where(Product.sku == "NEW-NO-SALES"))
    g = _card(client, demo, pid)
    assert g["min_price_minor"] is None and g["threshold_hint"] is None
    assert g["vat_payer"] is False and g["stock"] is None  # остаток не вносили — «не знаем», не 0


def test_card_stock_matches_stock_screen_and_buffer_default_zero(client, demo):
    shop = demo["shop_id"]
    pid, _, _ = _pid(demo)
    since = datetime(2026, 10, 1, tzinfo=timezone.utc)
    _set_baseline(demo, pid, 500, since)
    sold = _sold_since(demo, pid, since)
    g = _card(client, demo, pid)["stock"]
    s = client.get(f"/v1/shops/{shop}/products/{pid}/stock", headers=demo["headers"]).json()
    assert g["current"] == s["current"] == 500 - sold + s["returnedSince"]  # продажи уменьшили остаток
    assert g["buffer"] == 0 and g["for_sale"] == g["current"]  # буфер по умолчанию 0

    r = client.put(f"/v1/shops/{shop}/products/{pid}/stock/buffer", json={"buffer": 7}, headers=demo["headers"])
    assert r.status_code == 200, r.text
    g = _card(client, demo, pid)["stock"]
    assert g["buffer"] == 7 and g["for_sale"] == max(g["current"] - 7, 0) == r.json()["forSale"]


def test_card_stock_level_follows_10_5_3(client, demo):
    pid, _, _ = _pid(demo)
    now = datetime.now(timezone.utc)
    for qty, level in [(11, None), (10, "t10"), (6, "t10"), (5, "t5"), (4, "t5"), (3, "t3"), (1, "t3"), (0, "out")]:
        _set_baseline(demo, pid, qty, now)
        g = _card(client, demo, pid)["stock"]
        assert g["level"] == level, (qty, g)
