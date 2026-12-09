"""QA-FIN (независимый аудит, 10.12.2026): деньги через API и синхронизацию Kaspi (мок).

Эталонные числа — из tests/test_qa_fin_reference.py (свой код). Ошибки — xfail(strict=True, "QA-FIN-<n>").
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from tests.test_e2e_profit_by_hand import _order
from tests.test_qa_fin_reference import T, ref_bp, ref_net, ref_net_rate
from tests.test_seller_access import _connect, _seller, env  # noqa: F401 — фикстура Kaspi на моке


@pytest.fixture
def soft_client():
    """Клиент, который возвращает 500 ответом, а не исключением (видно, что увидит приложение)."""
    from app.main import app

    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def seller(soft_client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "billing_enforced", False)
    headers, shop_id = _seller(soft_client, "qa-fin@example.com")
    return soft_client, headers, shop_id


# ------------------------------------------------------------------------------------------------------------------
# 1. Ввод денег и ставок: недопустимые значения — 422, не 500
# ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value", ["10", "7,5", "0"])
def test_commission_valid(seller, value):
    client, headers, shop_id = seller
    r = client.post(f"/v1/shops/{shop_id}/commissions", headers=headers, json={"category": "c", "rate_percent": value})
    assert r.status_code == 201, r.text


@pytest.mark.parametrize("value", ["abc", "-1", "100.001", "101"])
def test_commission_invalid_is_422(seller, value):
    client, headers, shop_id = seller
    r = client.post(f"/v1/shops/{shop_id}/commissions", headers=headers, json={"category": "c", "rate_percent": value})
    assert r.status_code == 422, r.text


@pytest.mark.xfail(strict=True, reason="QA-FIN-6: ставка/процент «NaN» или «Infinity» → 500 (Decimal-сравнение "
                                       "бросает InvalidOperation / OverflowError) вместо 422")
@pytest.mark.parametrize("path,body", [
    ("commissions", {"category": "c", "rate_percent": "NaN"}),
    ("tax", {"enabled": True, "rate_percent": "NaN"}),
    ("expenses", {"kind": "ads", "percent": "NaN", "period_start": "2026-11-01", "period_end": "2026-11-30"}),
    ("expenses", {"kind": "ads", "amount": "Infinity", "period_start": "2026-11-01", "period_end": "2026-11-30"}),
])
def test_special_numbers_rejected_with_422(seller, path, body):
    client, headers, shop_id = seller
    r = client.post(f"/v1/shops/{shop_id}/{path}", headers=headers, json=body)
    assert r.status_code == 422, (r.status_code, r.text)


@pytest.mark.xfail(strict=True, reason="QA-FIN-6: сумма расхода больше предела BigInteger (1e17 ₸ = 1e19 тиынов) → "
                                       "500 при записи в БД вместо 422")
def test_huge_expense_amount_rejected(seller):
    client, headers, shop_id = seller
    r = client.post(f"/v1/shops/{shop_id}/expenses", headers=headers,
                    json={"kind": "other", "amount": "100000000000000000", "period_start": "2026-11-01",
                          "period_end": "2026-11-30"})
    assert r.status_code in (201, 422), r.text
    assert r.status_code == 422


def test_expense_amount_max_safe_roundtrip(seller):
    """Крупная, но допустимая сумма (90 трлн ₸) сохраняется и считается точно, без float."""
    client, headers, shop_id = seller
    r = client.post(f"/v1/shops/{shop_id}/expenses", headers=headers,
                    json={"kind": "other", "amount": "90000000000000.01", "period_start": "2026-11-01",
                          "period_end": "2026-11-01"})
    assert r.status_code == 201, r.text
    items = client.get(f"/v1/shops/{shop_id}/expenses", headers=headers).json()["items"]
    assert items[0]["amount_minor"] == 9_000_000_000_000_001


def test_tax_rate_validation(seller):
    client, headers, shop_id = seller
    ok = client.post(f"/v1/shops/{shop_id}/tax", headers=headers, json={"enabled": True, "rate_percent": "1,5"})
    assert ok.status_code == 201 and ok.json()["rate_bp"] == 150
    for bad in ["30.1", "1.25", "-1"]:
        r = client.post(f"/v1/shops/{shop_id}/tax", headers=headers, json={"enabled": True, "rate_percent": bad})
        assert r.status_code == 422, (bad, r.text)


# ------------------------------------------------------------------------------------------------------------------
# 2. Сквозные сценарии Kaspi (мок): НДС, рассрочка, возврат, одинаковый товар двумя позициями
# ------------------------------------------------------------------------------------------------------------------

def _kaspi_shop(client, monkeypatch, email):
    from app.config import settings

    monkeypatch.setattr(settings, "billing_enforced", False)
    headers, shop_id = _seller(client, email)
    assert _connect(client, headers, shop_id, seller="QAFIN-" + email[:4]).status_code == 201
    return headers, shop_id


def _costs(client, headers, shop_id, costs: dict[str, str]):
    products = {p["sku"]: p["product_id"] for p in client.get(
        f"/v1/shops/{shop_id}/products/missing-costs", headers=headers).json()["items"]}
    r = client.post(f"/v1/shops/{shop_id}/cost-versions/bulk", headers=headers, json={"items": [
        {"product_id": products[sku], "purchase": v} for sku, v in costs.items()], "apply_to_history": True})
    assert r.status_code == 200, r.text


def test_kaspi_non_vat_sale_matches_reference(client, env, monkeypatch):  # noqa: F811
    headers, shop_id = _kaspi_shop(client, monkeypatch, "fin-a@example.com")
    created = datetime.now(timezone.utc) - timedelta(days=4)
    _order(env, "N-1", created, "COMPLETED", [{"id": "EN1", "idx": 0, "qty": 3, "basePrice": 3333}],
           seller_delivery=699)
    assert client.post(f"/v1/shops/{shop_id}/kaspi/sync", headers=headers).status_code == 200
    _costs(client, headers, shop_id, {"K0": "1234.56"})
    cats = {p["category"] for p in client.get(f"/v1/shops/{shop_id}/products?period=30d", headers=headers)
            .json()["items"]}
    for c in cats:
        client.post(f"/v1/shops/{shop_id}/commissions", headers=headers, json={"category": c, "rate_percent": "12,5"})
    kpi = client.get(f"/v1/shops/{shop_id}/overview?period=30d", headers=headers).json()["kpi"]
    gross = 3 * 3333 * T
    delivery = 699 * T + ref_bp(699 * T, 1600)
    expected = gross - 3 * 123_456 - ref_bp(gross, 1250) - delivery
    assert kpi["net_sales_minor"] == gross
    assert kpi["profit_minor"] == expected, (kpi, expected)


def test_kaspi_vat_payer_sale_matches_reference(client, env, monkeypatch):  # noqa: F811
    headers, shop_id = _kaspi_shop(client, monkeypatch, "fin-b@example.com")
    assert client.patch(f"/v1/shops/{shop_id}", headers=headers, json={"vat_payer": True}).status_code == 200
    created = datetime.now(timezone.utc) - timedelta(days=4)
    _order(env, "V-1", created, "COMPLETED", [{"id": "EV1", "idx": 0, "qty": 1, "basePrice": 8000}], credit=True)
    assert client.post(f"/v1/shops/{shop_id}/kaspi/sync", headers=headers).status_code == 200
    _costs(client, headers, shop_id, {"K0": "3000"})
    kpi = client.get(f"/v1/shops/{shop_id}/overview?period=30d", headers=headers).json()["kpi"]
    gross = 8000 * T
    expected = ref_net(gross) - 3000 * T - ref_bp(gross, ref_net_rate(1300))
    assert kpi["profit_minor"] == expected, (kpi, expected)


@pytest.mark.xfail(strict=True, reason="QA-FIN-1: плательщик НДС, рассрочка, полный возврат на склад — "
                                       "прибыль −10,65 ₸ вместо 0 (возвращённая комиссия ÷1,16, а не по таблице)")
def test_kaspi_vat_payer_installment_full_return_is_zero(client, env, monkeypatch):  # noqa: F811
    headers, shop_id = _kaspi_shop(client, monkeypatch, "fin-c@example.com")
    assert client.patch(f"/v1/shops/{shop_id}", headers=headers, json={"vat_payer": True}).status_code == 200
    created = datetime.now(timezone.utc) - timedelta(days=4)
    _order(env, "R-1", created, "RETURNED", [{"id": "ER1", "idx": 0, "qty": 1, "basePrice": 8000}], credit=True,
           to_warehouse=True)
    assert client.post(f"/v1/shops/{shop_id}/kaspi/sync", headers=headers).status_code == 200
    _costs(client, headers, shop_id, {"K0": "3000"})
    kpi = client.get(f"/v1/shops/{shop_id}/overview?period=30d", headers=headers).json()["kpi"]
    assert kpi["profit_minor"] == 0, kpi


@pytest.mark.xfail(strict=True, reason="QA-FIN-12: один товар двумя позициями заказа с разной ценой — "
                                       "_reconcile берёт цену последней позиции на всё количество (выручка неверна)")
def test_kaspi_same_product_two_prices_keeps_revenue(client, env, monkeypatch):  # noqa: F811
    headers, shop_id = _kaspi_shop(client, monkeypatch, "fin-d@example.com")
    created = datetime.now(timezone.utc) - timedelta(days=4)
    _order(env, "D-1", created, "COMPLETED", [{"id": "ED1", "idx": 0, "qty": 1, "basePrice": 5000},
                                              {"id": "ED2", "idx": 0, "qty": 1, "basePrice": 3000}])
    assert client.post(f"/v1/shops/{shop_id}/kaspi/sync", headers=headers).status_code == 200
    kpi = client.get(f"/v1/shops/{shop_id}/overview?period=30d", headers=headers).json()["kpi"]
    assert kpi["net_sales_minor"] == 8000 * T, kpi


def test_kaspi_cancelled_after_transit_no_profit_effect(client, env, monkeypatch):  # noqa: F811
    headers, shop_id = _kaspi_shop(client, monkeypatch, "fin-e@example.com")
    created = datetime.now(timezone.utc) - timedelta(days=4)
    _order(env, "C-1", created, "CANCELLED", [{"id": "EC1", "idx": 0, "qty": 2, "basePrice": 4000}],
           seller_delivery=699)
    assert client.post(f"/v1/shops/{shop_id}/kaspi/sync", headers=headers).status_code == 200
    kpi = client.get(f"/v1/shops/{shop_id}/overview?period=30d", headers=headers).json()["kpi"]
    assert (kpi["net_sales_minor"], kpi["profit_minor"]) == (0, 0), kpi


@pytest.mark.xfail(strict=True, reason="QA-FIN-13: ставка рассрочки выбирается по дате создания заказа в UTC, а не "
                                       "по дню магазина (Алматы): заказ в 01:00 01.12 по Алматы получает ставку 30.11")
def test_kaspi_installment_rate_uses_shop_local_day(client, env, monkeypatch):  # noqa: F811
    headers, shop_id = _kaspi_shop(client, monkeypatch, "fin-f@example.com")
    for eff, pct in [(None, "13"), ("2026-12-01", "14")]:
        body = {"category": "Рассрочка Kaspi", "rate_percent": pct}
        if eff:
            body["effective_from"] = eff
        assert client.post(f"/v1/shops/{shop_id}/commissions", headers=headers, json=body).status_code == 201
    created = datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc)  # 01:00 01.12.2026 по Алматы (UTC+5)
    _order(env, "I-1", created, "COMPLETED", [{"id": "EI1", "idx": 0, "qty": 1, "basePrice": 10000}], credit=True)
    assert client.post(f"/v1/shops/{shop_id}/kaspi/sync", headers=headers).status_code == 200
    orders = client.get(f"/v1/shops/{shop_id}/orders?period=30d", headers=headers).json()["items"]
    detail = client.get(f"/v1/shops/{shop_id}/orders/{orders[0]['id']}", headers=headers).json()
    assert detail["items"][0]["commission_minor"] == ref_bp(10_000 * T, 1400), detail["items"][0]
