"""QA-аудит (выгрузки): Excel «Отчёт о прибыли» и ZIP «Скачать мои данные» — содержимое, итоги против API,
листы, защита от формул, пустые и большие данные. Файлы открываются openpyxl."""

from __future__ import annotations

import io
import json
import time
import zipfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import openpyxl
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.db import engine
from app.models import ExpenseEntry, Order, OrderItem, Product, Shop
from tests.conftest import confirm_age, login

DANGER = ['=HYPERLINK("http://evil.example","x")', "+1+1", "-2+3", "@SUM(A1)", "\t=1", "\r=1"]


def _xlsx(client, demo, period="30d"):
    r = client.get(f"/v1/shops/{demo['shop_id']}/exports/profit.xlsx", params={"period": period},
                   headers=demo["headers"])
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml")
    return r, openpyxl.load_workbook(io.BytesIO(r.content))


def _rows(ws):
    return [list(r) for r in ws.iter_rows(min_row=2, values_only=True)]


def test_profit_xlsx_sheets_headers_and_filename(client, demo):
    r, wb = _xlsx(client, demo)
    assert wb.sheetnames == ["Сводка", "Товары", "Заказы", "Не хватает данных"]
    assert all(len(n) <= 31 for n in wb.sheetnames)
    cd = r.headers["content-disposition"]
    assert cd.startswith("attachment; filename=\"satti-pribyl-") and cd.endswith('.xlsx"')
    cd.encode("ascii")  # имя файла латиницей — без проблем с кириллицей в заголовке
    assert [c.value for c in wb["Товары"][1]][0] == "Артикул"


def test_profit_xlsx_summary_matches_profit_breakdown_api_exactly(client, demo):
    _r, wb = _xlsx(client, demo)
    api = client.get(f"/v1/shops/{demo['shop_id']}/profit-breakdown", params={"period": "30d"},
                     headers=demo["headers"]).json()
    summary = {row[0]: row[1] for row in wb["Сводка"].iter_rows(values_only=True) if row and row[0]}
    for step in api["steps"]:
        cell = summary[step["label"]]
        assert Decimal(str(cell)) == Decimal(step["minor"]).scaleb(-2), step["label"]
    assert Decimal(str(summary["Покрытие данными, %"])) == Decimal(api["coverage_bp"]).scaleb(-2)
    assert summary["Период"] == f"{api['period']['from']} – {api['period']['to']}"


def test_profit_xlsx_products_sheet_totals_match_breakdown(client, demo):
    _r, wb = _xlsx(client, demo)
    api = client.get(f"/v1/shops/{demo['shop_id']}/profit-breakdown", params={"period": "30d"},
                     headers=demo["headers"]).json()
    steps = {s["key"]: s["minor"] for s in api["steps"]}
    rows = _rows(wb["Товары"])
    to_minor = lambda v: int(Decimal(str(v)) * 100) if v is not None else 0  # noqa: E731
    complete = [r for r in rows if r[10] == "полные данные"]
    assert sum(to_minor(r[3]) for r in complete) == steps["net_sales"]
    assert sum(to_minor(r[3]) for r in rows) == api["net_sales_all_minor"]
    # по каждому товару — те же числа, что в списке товаров приложения
    prods = {}
    cursor = None
    while True:
        page = client.get(f"/v1/shops/{demo['shop_id']}/products",
                          params={"period": "30d", "limit": 50, **({"cursor": cursor} if cursor else {})},
                          headers=demo["headers"]).json()
        prods.update({p["sku"]: p for p in page["items"]})
        cursor = page["next_cursor"]
        if not cursor:
            break
    for r in rows:
        p = prods[r[0]]
        assert r[2] == p["sold_qty"] and to_minor(r[3]) == p["net_sales_minor"], r[0]
        if r[8] is not None:
            assert to_minor(r[8]) == p["profit_minor"], r[0]


@pytest.mark.xfail(strict=True, reason="QA-API-16: в одном файле лист «Товары» и «Сводка» расходятся: себестоимость и "
                                       "комиссия на «Товарах» включают возвращённые единицы, а чистые продажи — нет; "
                                       "прибыль товара включает рекламу, которой нет в колонках (строка не сходится)")
def test_profit_xlsx_products_columns_reconcile_with_summary(client, demo):
    _r, wb = _xlsx(client, demo)
    api = client.get(f"/v1/shops/{demo['shop_id']}/profit-breakdown", params={"period": "30d"},
                     headers=demo["headers"]).json()
    steps = {s["key"]: s["minor"] for s in api["steps"]}
    to_minor = lambda v: int(Decimal(str(v)) * 100) if v is not None else 0  # noqa: E731
    complete = [r for r in _rows(wb["Товары"]) if r[10] == "полные данные"]
    assert sum(to_minor(r[4]) for r in complete) == -steps["cost"]
    assert sum(to_minor(r[5]) for r in complete) == -steps["commission"]
    for r in complete:  # строка сходится: продажи − себестоимость − комиссия − доставка − налог = прибыль
        assert to_minor(r[3]) - to_minor(r[4]) - to_minor(r[5]) - to_minor(r[6]) - to_minor(r[7]) == to_minor(r[8]), r[0]


def test_profit_xlsx_orders_sheet_has_unique_orders_and_money_is_numeric(client, demo):
    _r, wb = _xlsx(client, demo)
    rows = _rows(wb["Заказы"])
    assert rows and len({r[0] for r in rows}) == len(rows)
    for r in rows:
        assert isinstance(r[4], (int, float)) and r[4] >= 0
    for ws in wb:  # значения, а не формулы
        for row in ws.iter_rows():
            for c in row:
                assert c.data_type != "f", (ws.title, c.coordinate, c.value)


def test_formula_injection_is_neutralised_in_profit_xlsx(client, demo):
    with DbSession(engine) as db:
        shop = db.get(Shop, demo["shop_id"])
        shop.name = DANGER[3]
        sold = db.scalars(select(OrderItem.product_id).where(OrderItem.shop_id == shop.id)).all()
        products = db.scalars(select(Product).where(Product.id.in_(set(sold)))).all()
        for p, bad in zip(products, DANGER):
            p.name = bad
        db.commit()
    _r, wb = _xlsx(client, demo, period="90d")
    found = 0
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                if c.data_type == "f":
                    pytest.fail(f"formula in {ws.title}!{c.coordinate}: {c.value!r}")
                if isinstance(c.value, str):
                    assert not c.value.startswith(("=", "+", "-", "@", "\t", "\r")), (ws.title, c.value)
                    if c.value.startswith("'") and c.value[1:] in DANGER:
                        found += 1
    assert found >= len(DANGER)  # каждое опасное значение есть в файле, но как текст


def test_profit_xlsx_for_period_without_data(client, demo):
    _r, wb = _xlsx(client, demo, period="today")
    for name in ("Товары", "Заказы"):
        assert wb[name].max_row >= 1 and [c.value for c in wb[name][1]][0]  # заголовок есть всегда


def test_profit_xlsx_large_shop(client, demo):
    """5 000 заказов в периоде: файл строится, строк столько же, итог суммы по заказам совпадает с БД."""
    now = datetime.now(timezone.utc)
    with DbSession(engine) as db:
        pid = db.scalars(select(Product.id).where(Product.shop_id == demo["shop_id"])).first()
        for i in range(5000):
            t = now - timedelta(days=1, minutes=i)
            o = Order(shop_id=demo["shop_id"], number=f"BIG{i:06d}", status="completed", created_at=t, completed_at=t)
            db.add(o)
            db.flush()
            db.add(OrderItem(order_id=o.id, shop_id=demo["shop_id"], product_id=pid, qty=1, unit_price_minor=123_45))
        db.commit()
    t0 = time.perf_counter()
    _r, wb = _xlsx(client, demo, period="7d")
    elapsed = time.perf_counter() - t0
    big = [r for r in _rows(wb["Заказы"]) if str(r[0]).startswith("BIG")]
    assert len(big) == 5000
    assert sum(Decimal(str(r[4])) for r in big) == Decimal("123.45") * 5000
    assert elapsed < 60


# ---------- ZIP «Скачать мои данные» ----------

def _account_with_shop(client, email="export-qa@example.com"):
    tokens = login(client, email)
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    confirm_age(client, h)
    r = client.post("/v1/shops", json={"name": "Магазин «Ромашка» =1+1"}, headers=h)
    assert r.status_code in (200, 201), r.text
    return h, r.json()["id"]


def test_my_data_zip_contents(client):
    h, sid = _account_with_shop(client)
    with DbSession(engine) as db:
        db.add(Product(shop_id=sid, sku="-SKU1", name="@Кружка", category="Посуда"))
        today = datetime.now(timezone.utc).date()
        db.add(ExpenseEntry(shop_id=sid, kind="ads", amount_minor=100_00, period_start=today, period_end=today))
        db.commit()
    r = client.get("/v1/me/export", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert 'filename="satti-moi-dannye-' in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(z.namelist()) == ["assistant.json", "consents.json", "profile.json", "shop.xlsx",
                                    "subscription.json"]
    profile = json.loads(z.read("profile.json").decode("utf-8"))
    assert profile["email"] == "export-qa@example.com" and profile["shops"][0]["name"].startswith("Магазин «Ромашка»")
    wb = openpyxl.load_workbook(io.BytesIO(z.read("shop.xlsx")))
    assert wb.sheetnames == ["Товары", "Затраты", "Заказы", "Возвраты", "Комиссии", "Расходы", "Налог"]
    prod = _rows(wb["Товары"])
    assert prod == [["'Магазин «Ромашка» =1+1"[1:], "'-SKU1", "'@Кружка", "Посуда"]]
    exp = _rows(wb["Расходы"])
    assert exp[0][1] == "ads" and Decimal(str(exp[0][2])) == Decimal("100.00")
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                assert c.data_type != "f"


def test_my_data_zip_for_account_without_shops_is_valid(client):
    tokens = login(client, "empty-export@example.com")
    r = client.get("/v1/me/export", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    wb = openpyxl.load_workbook(io.BytesIO(z.read("shop.xlsx")))
    assert all(ws.max_row == 1 for ws in wb)  # только заголовки


def test_my_data_zip_has_no_kaspi_token_or_buyer_data(client):
    from app import kaspi as kaspi_service
    from app.models import KaspiConnection

    h, sid = _account_with_shop(client, "export-token@example.com")
    with DbSession(engine) as db:
        db.add(KaspiConnection(shop_id=sid, seller_id="S-1", status="active", price_key="pk-secret-123",
                               token_enc=kaspi_service.encrypt_token("super-secret-token-123"),
                               connected_at=datetime.now(timezone.utc)))
        db.commit()
    blob = zipfile.ZipFile(io.BytesIO(client.get("/v1/me/export", headers=h).content))
    for name in blob.namelist():
        data = blob.read(name)
        if name.endswith(".xlsx"):
            inner = zipfile.ZipFile(io.BytesIO(data))
            data = b"".join(inner.read(n) for n in inner.namelist())
        assert b"super-secret-token-123" not in data and b"pk-secret-123" not in data, name


def test_demo_cannot_download_my_data(client, demo):
    r = client.get("/v1/me/export", headers=demo["headers"])
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_required"


def test_my_data_export_rate_limit(client):
    tokens = login(client, "limit-export@example.com")
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    codes = [client.get("/v1/me/export", headers=h).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
