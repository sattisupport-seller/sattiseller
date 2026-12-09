"""QA-аудит (API): контракт маршрутов — вход, формат ошибок, пагинация, OpenAPI против клиента приложения,
импорт файлов, сверка Kaspi Pay. Без сети."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[2]
MOBILE_OPENAPI = ROOT / "mobile" / "src" / "api" / "openapi.json"
MOBILE_SCHEMA_TS = ROOT / "mobile" / "src" / "api" / "schema.ts"

# Маршруты без входа — по замыслу (служебные, вход, демо, шаблоны, телеметрия, аналитика)
PUBLIC = {
    ("GET", "/v1/health"), ("GET", "/v1/app/config"), ("POST", "/v1/auth/apple"), ("POST", "/v1/auth/google"),
    ("POST", "/v1/auth/email/start"), ("POST", "/v1/auth/email/verify"), ("POST", "/v1/auth/refresh"),
    ("POST", "/v1/demo/session"), ("GET", "/v1/demo/price-list"), ("GET", "/v1/templates/costs"),
    ("POST", "/v1/analytics/events"), ("POST", "/v1/telemetry/errors"),
}


def _routes():
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            yield method.upper(), path


def _is_error_shape(body) -> bool:
    return (isinstance(body, dict) and isinstance(body.get("error"), dict)
            and {"code", "message", "error_id"} <= set(body["error"]))


def test_every_non_public_route_requires_auth_with_spec_error_shape():
    tc = TestClient(app, raise_server_exceptions=False)
    bad = []
    for method, path in _routes():
        if (method, path) in PUBLIC:
            continue
        r = tc.request(method, re.sub(r"\{[^}]+\}", "x", path), json={})
        if r.status_code != 401 or not _is_error_shape(r.json()):
            bad.append((method, path, r.status_code))
    assert bad == []


def test_public_route_list_is_exactly_what_is_exposed_without_auth():
    tc = TestClient(app, raise_server_exceptions=False)
    open_routes = set()
    for method, path in _routes():
        r = tc.request(method, re.sub(r"\{[^}]+\}", "x", path), json={})
        if r.status_code != 401:
            open_routes.add((method, path))
    assert open_routes == PUBLIC


def test_garbage_and_expired_bearer_are_401(client):
    for h in ({"Authorization": "Bearer nope"}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer "}):
        r = client.get("/v1/me", headers=h)
        assert r.status_code == 401 and _is_error_shape(r.json())


@pytest.mark.xfail(strict=True, reason="QA-API-8: ошибки валидации FastAPI (422) отдаются как {\"detail\": [...]}, "
                                       "а не {\"error\": {code, message, error_id}} (spec 5.1); клиент приложения "
                                       "читает body?.error.code → TypeError вместо понятной ошибки")
def test_validation_error_uses_spec_error_shape(client, demo):
    r = client.post("/v1/auth/email/start", json={})
    assert r.status_code == 422
    assert _is_error_shape(r.json())


def test_validation_error_status_is_422_not_500(client, demo):
    tc = TestClient(app, raise_server_exceptions=False)
    sid = demo["shop_id"]
    cases = [
        ("POST", f"/v1/shops/{sid}/ai/ask", {"question": ""}),
        ("POST", f"/v1/shops/{sid}/ai/ask", {"question": "x" * 501}),
        ("POST", "/v1/ai/feedback", {"shop_id": sid, "kind": "bogus"}),
        ("POST", "/v1/ai/consent", {"granted": "maybe"}),
        ("PATCH", "/v1/notification-settings", {"weekly_summary": "x"}),
        ("POST", "/v1/devices/push-token", {"token": "short", "platform": "ios"}),
    ]
    for method, path, body in cases:
        r = tc.request(method, path, json=body, headers=demo["headers"])
        assert r.status_code in (403, 422), (path, r.status_code, r.text)


def test_other_shop_is_not_accessible(client, demo):
    other = client.post("/v1/demo/session", headers={"X-Device-Id": "test-device-0009"}).json()
    for path in ("overview?period=7d", "orders", "products", "exports/profit.xlsx", "stock", "money"):
        r = client.get(f"/v1/shops/{other['shop_id']}/{path}", headers=demo["headers"])
        assert r.status_code in (403, 404) and _is_error_shape(r.json()), (path, r.status_code)
    # Kaspi выключен: статус отвечает {"enabled": false} до проверки магазина — данных магазина в ответе нет
    r = client.get(f"/v1/shops/{other['shop_id']}/kaspi/connection", headers=demo["headers"])
    assert r.status_code == 200 and r.json() == {"enabled": False, "status": "not_connected"}


def test_other_shop_kaspi_status_is_refused_when_kaspi_is_on(client, demo, monkeypatch):
    from tests.test_kaspi import _set_admin_flag
    from app.config import settings

    monkeypatch.setattr(settings, "kaspi_connection_enabled", True)
    _set_admin_flag(True)
    other = client.post("/v1/demo/session", headers={"X-Device-Id": "test-device-0010"}).json()
    for method, path in (("GET", "kaspi/connection"), ("POST", "kaspi/sync"), ("PUT", "kaspi/stores")):
        r = client.request(method, f"/v1/shops/{other['shop_id']}/{path}", json={"store_ids": []},
                           headers=demo["headers"])
        assert r.status_code in (403, 404) and _is_error_shape(r.json()), (path, r.status_code)


# ---------- пагинация ----------

def test_orders_pagination_caps_at_50_and_cursor_walks_without_duplicates(client, demo):
    sid, h = demo["shop_id"], demo["headers"]
    first = client.get(f"/v1/shops/{sid}/orders", params={"period": "90d", "limit": 500}, headers=h).json()
    assert len(first["items"]) <= 50
    total, seen, cursor = first["total"], [], None
    for _ in range(100):
        params = {"period": "90d", "limit": 50, **({"cursor": cursor} if cursor else {})}
        page = client.get(f"/v1/shops/{sid}/orders", params=params, headers=h).json()
        seen += [o["id"] for o in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == total == len(set(seen))


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": -5}, {"cursor": "abc"}, {"cursor": "-10"},
                                    {"cursor": "99999999"}])
def test_orders_pagination_bad_params_do_not_fail(client, demo, params):
    r = client.get(f"/v1/shops/{demo['shop_id']}/orders", params={"period": "30d", **params}, headers=demo["headers"])
    assert r.status_code == 200
    assert 0 <= len(r.json()["items"]) <= 50


def test_products_pagination_caps_at_50(client, demo):
    r = client.get(f"/v1/shops/{demo['shop_id']}/products", params={"limit": 1000}, headers=demo["headers"])
    assert r.status_code == 200 and len(r.json()["items"]) <= 50


# ---------- OpenAPI против клиента приложения ----------

def test_mobile_openapi_copy_matches_live_server_schema():
    live = app.openapi()
    saved = json.loads(MOBILE_OPENAPI.read_text(encoding="utf-8"))
    assert saved["paths"] == live["paths"]
    assert saved.get("components") == live.get("components")


def test_generated_schema_ts_covers_every_path_and_model():
    saved = json.loads(MOBILE_OPENAPI.read_text(encoding="utf-8"))
    ts = MOBILE_SCHEMA_TS.read_text(encoding="utf-8")
    missing_paths = [p for p in saved["paths"] if f'"{p}"' not in ts]
    missing_models = [k for k in saved["components"]["schemas"] if not re.search(rf"\b{re.escape(k)}\s*:", ts)]
    assert missing_paths == [] and missing_models == []


def test_every_path_called_by_the_app_exists_on_the_server():
    """Пути из кода приложения (mobile/src, mobile/app) — есть в OpenAPI; скрытый /analytics/batch — отдельно."""
    pats = [re.compile("^" + re.sub(r"\{[^}]+\}", "[^/]+", p) + "$") for p in app.openapi()["paths"]]
    called = set()
    for folder in ("src", "app"):
        for f in (ROOT / "mobile" / folder).rglob("*.ts*"):
            if ".test." in f.name or "schema.ts" in f.name:
                continue
            for m in re.finditer(r"(?:request|api\w*)(?:<[^>]*>)?\(\s*[`'\"](/[a-z][^`'\"]*)", f.read_text(encoding="utf-8")):
                called.add(m.group(1))
    unknown = []
    for p in called:
        q = "/v1" + re.sub(r"\$\{[^}]+\}", "X", p).split("?")[0]
        if not any(r.match(q) for r in pats):
            unknown.append(p)
    assert len(called) > 30
    unknown = [p for p in unknown if p != "/auth/${provider}"]  # provider = apple | google — оба есть в схеме
    assert "/v1/auth/apple" in app.openapi()["paths"] and "/v1/auth/google" in app.openapi()["paths"]
    assert sorted(unknown) == ["/analytics/batch"]  # маршрут есть, но скрыт из схемы (include_in_schema=False)


# ---------- импорт файлов ----------

def _upload(client, demo, name, data, ctype="text/csv"):
    return client.post(f"/v1/shops/{demo['shop_id']}/imports", headers=demo["headers"],
                       files={"file": (name, data, ctype)})


def test_import_cp1251_csv_is_read_with_cyrillic_headers(client, demo):
    data = "Артикул;Закупка, ₸\nD001;1 500\n".replace("₸", "").encode("cp1251")
    r = _upload(client, demo, "закупка.csv", data)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["mapping"]["sku"] == "Артикул" and body["mapping"]["purchase"].startswith("Закупка")
    assert body["filename"] == "закупка.csv"


@pytest.mark.parametrize("name,data,status", [
    ("x.xlsx", b"PK\x03\x04garbage-not-a-zip", 400),
    ("x.csv", "Артикул;Закупка\nD001;100\n".encode("utf-16"), 400),
    ("x.xls", b"\xd0\xcf\x11\xe0", 400),
    ("x.pdf", b"%PDF-1.4", 400),
    ("x.csv", b"", 400),
])
def test_import_malformed_files_are_clean_4xx(client, demo, name, data, status):
    r = _upload(client, demo, name, data)
    assert r.status_code == status and _is_error_shape(r.json()), r.text


def test_import_too_large_is_413(client, demo):
    from app.config import settings

    r = _upload(client, demo, "big.csv", b"a;b\n" + b"1;2\n" * (settings.import_max_bytes // 4 + 10))
    assert r.status_code == 413 and r.json()["error"]["code"] == "import_too_large"


def test_import_duplicates_are_reported_and_error_file_is_formula_safe(client, demo):
    data = "Артикул;Закупка\nD001;100\nD001;200\n=HYPERLINK(\"http://x\");300\n@SUM(1);abc\n".encode("utf-8")
    r = _upload(client, demo, "dup.csv", data)
    assert r.status_code == 201, r.text
    iid = r.json()["id"]
    sid, h = demo["shop_id"], demo["headers"]
    prev = client.get(f"/v1/shops/{sid}/imports/{iid}/preview", headers=h).json()
    assert prev["valid_rows"] == 0 and prev["errors_count"] >= 3
    csv_text = client.get(f"/v1/shops/{sid}/imports/{iid}/errors", headers=h).text
    for line in csv_text.splitlines()[1:]:
        for cell in line.split(";")[1:]:
            assert not cell.strip('"').startswith(("=", "+", "-", "@")), line


# ---------- сверка Kaspi Pay (Excel/CSV) ----------

@pytest.mark.xfail(strict=True, reason="QA-API-12: сумма «Infinity»/«inf» в выгрузке Kaspi Pay — OverflowError "
                                       "не перехватывается, ответ 500 вместо ошибки строки")
def test_pay_report_with_infinite_amount_is_not_500(demo):
    tc = TestClient(app, raise_server_exceptions=False)
    data = "Номер заказа;Сумма\n123;Infinity\n456;1000\n".encode("utf-8")
    r = tc.post(f"/v1/shops/{demo['shop_id']}/kaspi/pay-report", headers=demo["headers"],
                files={"file": ("pay.csv", data, "text/csv")})
    assert r.status_code < 500, r.text


def test_pay_report_without_required_columns_is_422(client, demo):
    r = client.post(f"/v1/shops/{demo['shop_id']}/kaspi/pay-report", headers=demo["headers"],
                    files={"file": ("pay.csv", "Foo;Bar\n1;2\n".encode("utf-8"), "text/csv")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "kaspi_pay_columns"


def test_pay_money_rounding_half_up_characterization():
    """money_minor: Decimal.to_integral_value() — по умолчанию ROUND_HALF_EVEN. Половина тиына: 0,005 ₸."""
    from app.kaspi_pay import money_minor

    assert money_minor("12 345,50 ₸") == 1234550
    assert money_minor("(1 000)") == -100000
    assert money_minor("−1 000") == -100000
    assert money_minor("0,005") == 0  # ROUND_HALF_EVEN; HALF_UP дал бы 1 (см. QA-API-13)
