"""К-38 (владелец 7.12): реклама из «Расходов» применяется к товарам и к прибыли на главном экране.

Раньше реклама вычиталась только в «Прибыль магазина» на экране «Прибыль»: у товаров и на главном
ничего не менялось.
"""


def _u(demo, tail):
    return f"/v1/shops/{demo['shop_id']}{tail}"


def _detail(client, demo, pid):
    return client.get(_u(demo, f"/products/{pid}?period=30d"), headers=demo["headers"]).json()


def _sold_product(client, demo):
    items = client.get(_u(demo, "/products?period=30d"), headers=demo["headers"]).json()["items"]
    for it in items:
        d = _detail(client, demo, it["product_id"])
        if d["economics"] and d["product"]["profit_minor"] is not None:
            return it["product_id"], d
    raise AssertionError("в демо нет товара с прибылью")


def _add(client, demo, period, **body):
    body = {"kind": "ads", "period_start": period["from"], "period_end": period["to"], **body}
    r = client.post(_u(demo, "/expenses"), json=body, headers=demo["headers"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_ads_for_one_product_lower_its_profit_and_show_in_marketing(client, demo):
    pid, before = _sold_product(client, demo)
    _add(client, demo, before["period"], amount="50000", product_id=pid)
    after = _detail(client, demo, pid)
    assert after["product"]["profit_minor"] == before["product"]["profit_minor"] - 5_000_000
    e0, e1 = before["economics"], after["economics"]
    assert e1["ads_minor"] > e0["ads_minor"]
    assert e1["marketing_minor"] - e0["marketing_minor"] == e1["ads_minor"] - e0["ads_minor"]
    assert e1["profit_per_unit_minor"] == e0["profit_per_unit_minor"] - (e1["ads_minor"] - e0["ads_minor"])

    listed = client.get(_u(demo, "/expenses"), headers=demo["headers"]).json()["items"]
    mine = [x for x in listed if x["product_id"] == pid]
    assert mine and mine[0]["product_name"] == before["product"]["name"]


def test_ads_without_product_are_split_by_sales_and_lower_overview(client, demo):
    ov0 = client.get(_u(demo, "/overview?period=30d"), headers=demo["headers"]).json()
    items0 = client.get(_u(demo, "/products?period=30d&limit=200"), headers=demo["headers"]).json()["items"]
    total0 = sum(i["profit_minor"] or 0 for i in items0)
    _add(client, demo, ov0["period"], amount="100000")
    ov1 = client.get(_u(demo, "/overview?period=30d"), headers=demo["headers"]).json()
    items1 = client.get(_u(demo, "/products?period=30d&limit=200"), headers=demo["headers"]).json()["items"]
    total1 = sum(i["profit_minor"] or 0 for i in items1)
    assert ov1["kpi"]["profit_minor"] == ov0["kpi"]["profit_minor"] - 10_000_000
    # делится только между товарами с известной прибылью; на товары без закупки часть не видна
    assert 0 < total0 - total1 <= 10_000_000


def test_product_only_for_ads(client, demo):
    pid, d = _sold_product(client, demo)
    r = client.post(_u(demo, "/expenses"), headers=demo["headers"], json={
        "kind": "other", "amount": "100", "period_start": d["period"]["from"], "period_end": d["period"]["to"],
        "product_id": pid})
    assert r.status_code == 422
