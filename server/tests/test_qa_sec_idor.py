"""QA-SEC (аудит безопасности 10.12.2026): разграничение доступа (IDOR) по всем маршрутам с идентификаторами.

Два аккаунта A и B, у A есть магазин с товаром, заказом, версией затрат, расходом, загрузкой файла и диалогом ИИ.
B пробует прочитать и изменить данные A двумя способами:
  1) путь с магазином A и токеном B;
  2) путь со СВОИМ магазином B, но с идентификаторами объектов A (товар, заказ, версия, расход, загрузка, диалог).
Ожидание: 403/404 и ни одного изменения данных A. Плюс изоляция демо-сессий (X-Device-Id) и админ-маршрутов.
"""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.db import engine
from app.models import (AIConversation, ExpenseEntry, ImportBatch, Order, OrderItem, Product, ProductCostVersion,
                        Shop)
from tests.conftest import confirm_age, login

SECRET_SKU = "A-SECRET-SKU-777"
SECRET_NAME = "Секретный товар A"
SECRET_SHOP = "Магазин-A-секрет"


def _owner(client, email, shop_name):
    tokens = login(client, email)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    confirm_age(client, headers)
    r = client.post("/v1/shops", headers=headers, json={"name": shop_name, "timezone": "Asia/Almaty", "language": "ru"})
    assert r.status_code == 201, r.text
    return headers, r.json()["id"]


def _xlsx(rows):
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture
def world(client):
    a_h, a_shop = _owner(client, "sec-owner-a@example.com", SECRET_SHOP)
    b_h, b_shop = _owner(client, "sec-owner-b@example.com", "Магазин B")
    now = datetime.now(timezone.utc)
    with DbSession(engine) as db:
        p = Product(shop_id=a_shop, sku=SECRET_SKU, name=SECRET_NAME, category="Электроника")
        db.add(p)
        db.flush()
        o = Order(shop_id=a_shop, number="A-ORDER-1", status="completed", created_at=now - timedelta(days=1),
                  completed_at=now - timedelta(days=1))
        db.add(o)
        db.flush()
        db.add(OrderItem(order_id=o.id, shop_id=a_shop, product_id=p.id, qty=1, unit_price_minor=1_000_000))
        db.commit()
        product_id, order_id = p.id, o.id
    r = client.post(f"/v1/shops/{a_shop}/products/{product_id}/cost-versions", headers=a_h,
                    json={"purchase": "2800"})
    assert r.status_code == 201, r.text
    with DbSession(engine) as db:
        version_id = db.scalar(select(ProductCostVersion.id).where(ProductCostVersion.shop_id == a_shop))
    r = client.post(f"/v1/shops/{a_shop}/expenses", headers=a_h,
                    json={"kind": "ads", "amount": "5000", "period_start": "2026-12-01", "period_end": "2026-12-05",
                          "product_id": product_id})
    assert r.status_code == 201, r.text
    expense_id = r.json()["id"]
    content = _xlsx([["Артикул", "Закупка, ₸"], [SECRET_SKU, 2900]])
    r = client.post(f"/v1/shops/{a_shop}/imports", headers=a_h,
                    files={"file": ("costs.xlsx", content,
                                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r.status_code == 201, r.text
    import_id = r.json()["id"]
    r = client.post(f"/v1/shops/{a_shop}/ai/ask", headers=a_h, json={"question": "Какая прибыль за 7 дней?"})
    assert r.status_code == 200, r.text
    with DbSession(engine) as db:
        conv_id = db.scalar(select(AIConversation.id).where(AIConversation.shop_id == a_shop))
    assert conv_id
    return {"a_h": a_h, "a_shop": a_shop, "b_h": b_h, "b_shop": b_shop, "product": product_id, "order": order_id,
            "version": version_id, "expense": expense_id, "import": import_id, "conv": conv_id}


def _routes(shop, w):
    """(метод, путь, json) — все маршруты с shop_id / id объекта. shop — чей магазин подставить в путь."""
    p, o, v, e, i, c = w["product"], w["order"], w["version"], w["expense"], w["import"], w["conv"]
    s = f"/v1/shops/{shop}"
    return [
        ("GET", f"{s}/overview?period=7d", None),
        ("GET", f"{s}/profit-breakdown?period=7d", None),
        ("GET", f"{s}/money", None),
        ("GET", f"{s}/orders?period=30d", None),
        ("GET", f"{s}/orders/{o}", None),
        ("GET", f"{s}/products?period=30d", None),
        ("GET", f"{s}/products/missing-costs", None),
        ("GET", f"{s}/products/{p}", None),
        ("GET", f"{s}/products/{p}/stock", None),
        ("PUT", f"{s}/products/{p}/stock", {"qty": 99}),
        ("POST", f"{s}/products/{p}/stock/returns", {"sellable": True}),
        ("POST", f"{s}/products/{p}/stock/picked-up", {"qty": 1, "sellable": True}),
        ("PUT", f"{s}/products/{p}/stock/buffer", {"buffer": 5}),
        ("POST", f"{s}/products/{p}/stock/receipt", {"qty": 3}),
        ("POST", f"{s}/products/{p}/stock/delist", {"confirm": True}),
        ("POST", f"{s}/products/{p}/stock/relist", None),
        ("GET", f"{s}/products/{p}/cost-versions", None),
        ("POST", f"{s}/products/{p}/cost-versions", {"purchase": "1"}),
        ("POST", f"{s}/cost-versions/{v}/cancel", None),
        ("POST", f"{s}/cost-versions/bulk", {"items": [{"product_id": p, "purchase": "1"}]}),
        ("GET", f"{s}/stock", None),
        ("GET", f"{s}/stock/delist-preview", None),
        ("GET", f"{s}/stock/alerts", None),
        ("POST", f"{s}/presentation/cost-percent", {"percent": 60}),
        ("GET", f"{s}/commissions", None),
        ("POST", f"{s}/commissions", {"category": "X", "rate_percent": "10"}),
        ("GET", f"{s}/tax", None),
        ("POST", f"{s}/tax", {"enabled": True, "rate_percent": "4"}),
        ("GET", f"{s}/expenses", None),
        ("POST", f"{s}/expenses", {"kind": "ads", "amount": "1", "period_start": "2026-12-01",
                                   "period_end": "2026-12-02", "product_id": p}),
        ("DELETE", f"{s}/expenses/{e}", None),
        ("PUT", f"{s}/imports/{i}/mapping", {"mapping": {"sku": "Артикул", "purchase": "Закупка, ₸"}}),
        ("GET", f"{s}/imports/{i}/preview", None),
        ("POST", f"{s}/imports/{i}/apply", {}),
        ("POST", f"{s}/imports/{i}/undo", None),
        ("GET", f"{s}/imports/{i}/errors", None),
        ("GET", f"{s}/subscription", None),
        ("POST", f"{s}/subscription/offer", {}),
        ("POST", f"{s}/subscription/trial", {}),
        ("GET", f"{s}/exports/profit.xlsx?period=30d", None),
        ("PATCH", f"{s}", {"name": "взлом"}),
        ("POST", f"{s}/ai/ask", {"question": "Сколько прибыли?", "conversation_id": c}),
        ("GET", f"/v1/ai/quota?shop_id={shop}", None),
        ("GET", f"/v1/ai/conversations?shop_id={shop}", None),
        ("POST", f"/v1/ai/reply-drafts?shop_id={shop}", {"question": "Где мой заказ?"}),
        ("POST", "/v1/ai/feedback", {"shop_id": shop, "turn_id": None, "kind": "flag"}),
        ("GET", f"{s}/kaspi/connection", None),
        ("POST", f"{s}/kaspi/sync", None),
        ("PUT", f"{s}/kaspi/stores", {"store_ids": ["A1"]}),
        ("DELETE", f"{s}/kaspi/connection", None),
    ]


# Ответ 200 без данных A — не утечка: статус Kaspi при выключенном Kaspi одинаков для любого id,
# а список версий под своим магазином фильтруется по магазину и пуст.
_HARMLESS_200 = ('{"enabled":false,"status":"not_connected"}', '{"items":[]}')


def _denied(r) -> bool:
    return r.status_code in (403, 404) or (r.status_code == 200 and r.text in _HARMLESS_200)


def _call(client, method, path, body, headers):
    if body is None:
        return client.request(method, path, headers=headers)
    return client.request(method, path, headers=headers, json=body)


def _snapshot(shop_id):
    with DbSession(engine) as db:
        return {
            "products": db.scalar(select(func.count()).select_from(Product).where(Product.shop_id == shop_id)),
            "versions_active": db.scalar(select(func.count()).select_from(ProductCostVersion).where(
                ProductCostVersion.shop_id == shop_id, ProductCostVersion.cancelled.is_(False))),
            "expenses": db.scalar(select(func.count()).select_from(ExpenseEntry).where(ExpenseEntry.shop_id == shop_id)),
            "import_status": db.scalar(select(ImportBatch.status).where(ImportBatch.shop_id == shop_id)),
            "convs": db.scalar(select(func.count()).select_from(AIConversation).where(AIConversation.shop_id == shop_id)),
            "name": db.get(Shop, shop_id).name,
        }


def test_b_cannot_touch_a_via_a_shop_path(client, world):
    before = _snapshot(world["a_shop"])
    leaks = []
    for method, path, body in _routes(world["a_shop"], world):
        r = _call(client, method, path, body, world["b_h"])
        if not _denied(r) or SECRET_SKU in r.text or SECRET_NAME in r.text or SECRET_SHOP in r.text:
            leaks.append((method, path, r.status_code, r.text[:120]))
    assert leaks == []
    assert _snapshot(world["a_shop"]) == before


def test_b_cannot_touch_a_objects_through_own_shop_path(client, world):
    """Объектные идентификаторы A под магазином B: магазин свой, объект чужой — должен быть 404."""
    before = _snapshot(world["a_shop"])
    object_routes = [r for r in _routes(world["b_shop"], world)
                     if any(world[k] in r[1] or (r[2] and world[k] in str(r[2]))
                            for k in ("product", "order", "version", "expense", "import", "conv"))]
    assert len(object_routes) >= 20
    leaks = []
    for method, path, body in object_routes:
        r = _call(client, method, path, body, world["b_h"])
        if not _denied(r) or SECRET_SKU in r.text or SECRET_NAME in r.text:
            leaks.append((method, path, r.status_code, r.text[:120]))
    assert leaks == []
    assert _snapshot(world["a_shop"]) == before


def test_ai_conversation_by_id_is_private(client, world):
    for method in ("GET", "DELETE"):
        r = client.request(method, f"/v1/ai/conversations/{world['conv']}", headers=world["b_h"])
        assert r.status_code in (403, 404), (method, r.status_code)
    assert client.get(f"/v1/ai/conversations/{world['conv']}", headers=world["a_h"]).status_code == 200


def test_ai_feedback_with_foreign_turn_does_not_copy_question(client, world):
    """Оценка чужого хода ИИ из своего магазина: вопрос A не должен попасть в жалобу B (видна админу)."""
    from app.models import AIFeedback, AITurn

    with DbSession(engine) as db:
        turn_id = db.scalar(select(AITurn.id).where(AITurn.shop_id == world["a_shop"]))
    r = client.post("/v1/ai/feedback", headers=world["b_h"],
                    json={"shop_id": world["b_shop"], "turn_id": turn_id, "kind": "flag"})
    assert r.status_code == 201
    with DbSession(engine) as db:
        fb = db.get(AIFeedback, r.json()["id"])
        assert fb.question_masked is None


def test_user_data_export_contains_only_own_data(client, world):
    import zipfile

    r = client.get("/v1/me/export", headers=world["b_h"])
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    blob = b"".join(z.read(n) for n in z.namelist())
    assert SECRET_SKU.encode() not in blob and SECRET_SHOP.encode() not in blob


def test_demo_sessions_are_isolated_from_each_other_and_from_accounts(client, world):
    d1 = client.post("/v1/demo/session", headers={"X-Device-Id": "sec-device-0001"}).json()
    d2 = client.post("/v1/demo/session", headers={"X-Device-Id": "sec-device-0002"}).json()
    h1 = {"Authorization": f"Bearer {d1['access_token']}"}
    h2 = {"Authorization": f"Bearer {d2['access_token']}"}
    assert d1["shop_id"] != d2["shop_id"]
    for path in (f"/v1/shops/{d2['shop_id']}/overview?period=7d", f"/v1/shops/{d2['shop_id']}/orders?period=7d"):
        assert client.get(path, headers=h1).status_code == 403
    # демо → магазин аккаунта и аккаунт → демо-магазин
    assert client.get(f"/v1/shops/{world['a_shop']}/overview?period=7d", headers=h1).status_code == 403
    assert client.get(f"/v1/shops/{d1['shop_id']}/overview?period=7d", headers=world["a_h"]).status_code == 403
    # демо не получает разделов аккаунта
    assert client.get("/v1/me/export", headers=h1).status_code == 403
    assert client.post("/v1/me/deletion/start", headers=h1).status_code == 403
    assert client.post("/v1/shops", headers=h1, json={"name": "x"}).status_code == 403
    # список магазинов демо — только свой
    shops = client.get("/v1/shops", headers=h1).json()
    assert d2["shop_id"] not in str(shops) and world["a_shop"] not in str(shops)


def test_demo_template_shop_is_not_reachable(client, world):
    from app.demo_template import TEMPLATE_SHOP_ID

    d1 = client.post("/v1/demo/session", headers={"X-Device-Id": "sec-device-0003"}).json()
    h1 = {"Authorization": f"Bearer {d1['access_token']}"}
    for h in (h1, world["a_h"]):
        assert client.get(f"/v1/shops/{TEMPLATE_SHOP_ID}/overview?period=7d", headers=h).status_code == 403


def test_admin_routes_are_hidden_for_regular_user(client, world, admin_email):
    paths = [("GET", "/v1/admin/stats"), ("GET", "/v1/admin/users"), ("GET", "/v1/admin/flags"),
             ("PUT", "/v1/admin/flags/ai_assistant"), ("GET", "/v1/admin/ai-feedback"), ("GET", "/v1/admin/errors"),
             ("GET", "/v1/admin/analytics"), ("GET", "/v1/admin/special-access"),
             ("POST", "/v1/admin/2fa/setup"), ("POST", "/v1/admin/session"),
             ("POST", "/v1/admin/users/x/block"), ("GET", "/v1/admin/users/x/shops"),
             ("GET", "/v1/admin/sellers/12345678")]
    for method, path in paths:
        body = {"enabled": True} if "flags/" in path else {"code": "000000"} if "session" in path else \
            {"blocked": True} if "block" in path else None
        r = _call(client, method, path, body, world["b_h"])
        assert r.status_code in (401, 403, 404), (path, r.status_code)
        assert r.status_code != 200


def test_admin_requires_2fa_session_even_for_owner_email(client, admin_email):
    tokens = login(client, admin_email)
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert client.get("/v1/admin/stats", headers=h).status_code == 403  # 2FA не включена
    r = client.post("/v1/admin/2fa/setup", headers=h)
    assert r.status_code == 200
    from app.admin import totp_code

    assert client.post("/v1/admin/2fa/enable", headers=h, json={"code": totp_code(r.json()["secret"])}).status_code == 200
    # без X-Admin-Session и с поддельной — отказ
    assert client.get("/v1/admin/stats", headers=h).status_code == 403
    assert client.get("/v1/admin/stats", headers={**h, "X-Admin-Session": "9999999999.deadbeef"}).status_code == 403


def test_admin_session_token_dies_with_login_session(client, admin_email):
    """Сессия админки привязана к сессии входа: после выхода тот же X-Admin-Session не работает."""
    import time as _t

    from app.admin import totp_code

    tokens = login(client, admin_email)
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    secret = client.post("/v1/admin/2fa/setup", headers=h).json()["secret"]
    assert client.post("/v1/admin/2fa/enable", headers=h, json={"code": totp_code(secret, _t.time() - 30)}).status_code == 200
    r = client.post("/v1/admin/session", headers=h, json={"code": totp_code(secret)})
    assert r.status_code == 200, r.text
    adm = {**h, "X-Admin-Session": r.json()["admin_session"]}
    assert client.get("/v1/admin/stats", headers=adm).status_code == 200
    # тот же шаг TOTP второй раз не принимается
    assert client.post("/v1/admin/session", headers=h, json={"code": totp_code(secret)}).status_code == 403
    tokens2 = login(client, admin_email)
    h2 = {"Authorization": f"Bearer {tokens2['access_token']}"}
    assert client.get("/v1/admin/stats", headers={**h2, "X-Admin-Session": adm["X-Admin-Session"]}).status_code == 403
    client.post("/v1/auth/logout", headers=h)
    assert client.get("/v1/admin/stats", headers=adm).status_code == 401
