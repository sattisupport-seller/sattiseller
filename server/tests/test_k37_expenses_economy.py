"""К-37 (30.11, просьбы владельца после работы друга-продавца):
1) расход на рекламу — суммой или процентом от оборота (чистых продаж за дни периода);
2) «Экономика одной продажи» — упаковка и прочие затраты отдельными строками (вычитались и раньше, но были скрыты
   в строке «Закупка и доставка до склада»)."""

from datetime import date, timedelta

from app.reports import Period, expenses_in


class _E:
    def __init__(self, kind, amount_minor, start, end, percent_bp=None):
        self.kind, self.amount_minor, self.percent_bp = kind, amount_minor, percent_bp
        self.period_start, self.period_end = start, end


def test_expenses_in_percent_of_net_sales_for_overlap_days():
    start, end = date(2026, 11, 1), date(2026, 11, 30)
    seen = []

    def sales(p: Period) -> int:
        seen.append((p.start, p.end))
        return 1_000_000_00  # 1 000 000 ₸ чистых продаж за пересечение

    e = _E("ads", 0, start, end, percent_bp=550)  # 5,5 %
    out = expenses_in([e], Period(date(2026, 11, 20), date(2026, 12, 10)), sales)
    assert out["ads"] == 55_000_00
    assert seen == [(date(2026, 11, 20), date(2026, 11, 30))]  # продажи — только за дни пересечения
    assert expenses_in([e], Period(date(2026, 11, 1), date(2026, 11, 5)), lambda p: -500)["ads"] == 0  # минус — 0
    fixed = _E("ads", 30_000_00, start, end)  # сумма — по-прежнему по дням
    assert expenses_in([fixed], Period(start, start + timedelta(days=9)), sales)["ads"] == 10_000_00


def test_ads_percent_via_api_shows_in_profit_breakdown(client, demo):
    sid, h = demo["shop_id"], demo["headers"]
    base = client.get(f"/v1/shops/{sid}/profit-breakdown?period=30d", headers=h).json()
    steps = {s["key"]: s["minor"] for s in base["steps"]}
    period = base["period"]
    # демо уже содержит расход «реклама» суммой; добавляем 10 % от оборота на тот же период
    bad = client.post(f"/v1/shops/{sid}/expenses", headers=h, json={
        "kind": "ads", "amount": "100", "percent": "10", "period_start": period["from"], "period_end": period["to"]})
    assert bad.status_code == 422  # сумма и процент сразу — нельзя
    bad = client.post(f"/v1/shops/{sid}/expenses", headers=h, json={
        "kind": "ads", "percent": "150", "period_start": period["from"], "period_end": period["to"]})
    assert bad.status_code == 422
    r = client.post(f"/v1/shops/{sid}/expenses", headers=h, json={
        "kind": "ads", "percent": "10", "period_start": period["from"], "period_end": period["to"]})
    assert r.status_code == 201, r.text
    after = client.get(f"/v1/shops/{sid}/profit-breakdown?period=30d", headers=h).json()
    steps2 = {s["key"]: s["minor"] for s in after["steps"]}
    ten_pct = (after["net_sales_all_minor"] * 1000 + 5000) // 10_000
    assert steps2["ads"] - steps["ads"] == -ten_pct
    assert steps2["store_profit"] - steps["store_profit"] == -ten_pct
    items = client.get(f"/v1/shops/{sid}/expenses", headers=h).json()["items"]
    pct = [i for i in items if i["percent_bp"] is not None]
    assert len(pct) == 1 and pct[0]["percent_bp"] == 1000 and pct[0]["amount_minor"] == ten_pct


def test_product_economics_shows_packaging_and_other_separately(client, demo):
    sid, h = demo["shop_id"], demo["headers"]
    products = client.get(f"/v1/shops/{sid}/products?period=30d", headers=h).json()["items"]
    pid = next(p["product_id"] for p in products if p["profit_minor"] is not None and p["sold_qty"] > 0)
    r = client.post(f"/v1/shops/{sid}/products/{pid}/cost-versions", headers=h, json={
        "purchase": "1000", "delivery_to_warehouse": "200", "packaging": "150", "other": "50",
        "effective_from": "2020-01-01"})
    assert r.status_code in (200, 201), r.text
    econ = client.get(f"/v1/shops/{sid}/products/{pid}?period=30d", headers=h).json()["economics"]
    assert econ["packaging_minor"] > 0 and econ["other_cost_minor"] > 0
    assert econ["purchase_delivery_minor"] + econ["packaging_minor"] + econ["other_cost_minor"] == econ["landed_minor"]
    assert econ["profit_per_unit_minor"] <= (econ["avg_price_minor"] - econ["landed_minor"])  # упаковка вычтена


def test_same_tax_rate_twice_is_saved_once(client, demo):
    """К-37 (30.11): двойное нажатие «Сохранить» на экране «Налог» не создаёт вторую одинаковую запись."""
    sid, h = demo["shop_id"], demo["headers"]
    before = len(client.get(f"/v1/shops/{sid}/tax", headers=h).json()["items"])
    for _ in range(2):
        assert client.post(f"/v1/shops/{sid}/tax", headers=h, json={"enabled": True, "rate_percent": "3"}).status_code == 201
    hist = client.get(f"/v1/shops/{sid}/tax", headers=h).json()["items"]
    assert len(hist) == before + 1
    assert client.post(f"/v1/shops/{sid}/tax", headers=h, json={"enabled": True, "rate_percent": "4"}).status_code == 201
    assert client.post(f"/v1/shops/{sid}/tax", headers=h, json={"enabled": True, "rate_percent": "3"}).status_code == 201
    assert len(client.get(f"/v1/shops/{sid}/tax", headers=h).json()["items"]) == before + 3  # 3 → 4 → 3 — смены
