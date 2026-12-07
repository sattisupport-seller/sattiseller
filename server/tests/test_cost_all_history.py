"""К-38 (владелец 7.12): затраты, изменённые вручную «ко всей истории», сразу меняют экономику одной продажи.

Раньше у товара с уже введёнными затратами новая версия всегда действовала «с сегодня» — прошлые продажи
и «Экономика одной продажи» не менялись, добавленные расходы не вычитались.
"""


def _url(demo, tail=""):
    return f"/v1/shops/{demo['shop_id']}{tail}"


def _product_with_economics(client, demo):
    items = client.get(_url(demo, "/products?period=90d"), headers=demo["headers"]).json()["items"]
    for it in items:
        d = client.get(_url(demo, f"/products/{it['product_id']}?period=90d"), headers=demo["headers"]).json()
        if d["economics"] and d["current_cost"]:
            return it["product_id"], d
    raise AssertionError("в демо нет товара с экономикой")


def _detail(client, demo, pid):
    return client.get(_url(demo, f"/products/{pid}?period=90d"), headers=demo["headers"]).json()


def _save(client, demo, pid, **extra):
    body = {"purchase": "1000", "delivery_to_warehouse": "200", "packaging": "300", "other": "500"}
    body.update(extra)
    r = client.post(_url(demo, f"/products/{pid}/cost-versions"), json=body, headers=demo["headers"])
    assert r.status_code == 201, r.text
    return r.json()


def test_all_history_changes_economics_and_undo_restores(client, demo):
    pid, before = _product_with_economics(client, demo)
    created = _save(client, demo, pid, apply_to_history=True)
    assert created["effective_from"] is None

    after = _detail(client, demo, pid)
    e = after["economics"]
    assert e["packaging_minor"] == 30_000
    assert e["other_cost_minor"] == 50_000
    assert e["purchase_delivery_minor"] == 120_000
    assert e["landed_minor"] == 200_000
    assert after["current_cost"]["purchase_minor"] == 100_000
    # прибыль с продажи — цена минус все вычеты, включая только что добавленные расходы
    expected = (e["avg_price_minor"] - e["landed_minor"] - e["commission_minor"] - e["delivery_minor"]
                - (e["tax_minor"] or 0) - e["ads_minor"])
    assert abs(e["profit_per_unit_minor"] - expected) <= 2  # округление средних
    assert e["profit_per_unit_minor"] != before["economics"]["profit_per_unit_minor"]

    r = client.post(_url(demo, f"/cost-versions/{created['id']}/cancel"), headers=demo["headers"])
    assert r.status_code == 200
    restored = _detail(client, demo, pid)
    assert restored["economics"] == before["economics"]
    assert restored["current_cost"] == before["current_cost"]


def test_from_today_keeps_past_sales(client, demo):
    pid, before = _product_with_economics(client, demo)
    created = _save(client, demo, pid, apply_to_history=False)
    assert created["effective_from"] is not None
    assert _detail(client, demo, pid)["economics"]["landed_minor"] == before["economics"]["landed_minor"]


def test_all_history_right_after_from_today_is_not_swallowed_as_duplicate(client, demo):
    pid, _ = _product_with_economics(client, demo)
    _save(client, demo, pid, apply_to_history=False)
    second = _save(client, demo, pid, apply_to_history=True)
    assert second["effective_from"] is None
    assert _detail(client, demo, pid)["economics"]["landed_minor"] == 200_000


def test_marketing_is_deducted_and_shown(client, demo):
    """К-38 (владелец 7.12): «Маркетинг» на единицу — отдельная строка; прибыль с продажи — после него."""
    pid, before = _product_with_economics(client, demo)
    v = _save(client, demo, pid, apply_to_history=True, marketing="700")
    assert v["marketing_minor"] == 70_000
    d = _detail(client, demo, pid)
    e = d["economics"]
    assert e["marketing_minor"] == 70_000 + e["ads_minor"]
    assert e["landed_minor"] == 270_000  # 1000 + 200 + 300 + 500 + 700
    assert e["purchase_delivery_minor"] == 120_000
    assert d["current_cost"]["marketing_minor"] == 70_000
    expected = (e["avg_price_minor"] - e["landed_minor"] - e["commission_minor"] - e["delivery_minor"]
                - (e["tax_minor"] or 0) - e["ads_minor"])
    assert abs(e["profit_per_unit_minor"] - expected) <= 2
