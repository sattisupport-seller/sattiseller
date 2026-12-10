"""QA-PERF: генератор синтетического «большого магазина» для замеров производительности.

Только синтетические данные. База — отдельный файл SQLite (НЕ demo_phone.db / kaspi_test.db).
Схема создаётся alembic upgrade head (запускайте до генерации) — так проверяются и индексы миграций.

Запуск из папки server:
    $env:DATABASE_URL='sqlite:///C:/.../perf.db'
    .venv\\Scripts\\python.exe -m alembic upgrade head
    .venv\\Scripts\\python.exe tests/perf_qa/gen_shop.py --products 2000 --orders 50000 --days 730

Печатает shop_id, user_id и access-токен (сессия создаётся напрямую через app.auth.issue_tokens).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def uid() -> str:
    return uuid.uuid4().hex


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--products", type=int, default=2000)
    ap.add_argument("--orders", type=int, default=50_000)
    ap.add_argument("--days", type=int, default=730)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=None, help="JSON с идентификаторами и токеном")
    args = ap.parse_args()

    from sqlalchemy import insert
    from sqlalchemy.orm import Session as DbSession

    from app.auth import issue_tokens
    from app.db import engine
    from app.models import (CommissionPreset, ExpenseEntry, Order, OrderItem, Product, ProductCostVersion,
                            ProductStock, ReturnEvent, Shop, StockMovement, TaxRate, User)

    rnd = random.Random(args.seed)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    t0 = time.perf_counter()
    user_id, shop_id = uid(), uid()
    cats = [f"Категория {i}" for i in range(12)]

    with engine.begin() as c:
        c.execute(insert(User.__table__), [dict(id=user_id, email=f"perf-{user_id[:8]}@example.invalid", locale="ru",
                                                created_at=now, age_confirmed_at=now)])
        c.execute(insert(Shop.__table__), [dict(id=shop_id, owner_user_id=user_id, is_demo=False, name="PERF магазин",
                                                timezone="Asia/Almaty", language="ru", created_at=now,
                                                vat_payer=False, presentation_mode=False, example_cost_pct=60)])
        products = []
        for i in range(args.products):
            products.append(dict(id=uid(), shop_id=shop_id, sku=f"SKU{i:05d}", name=f"Товар {i}",
                                 category=cats[i % len(cats)]))
        c.execute(insert(Product.__table__), products)
        prices = {p["id"]: rnd.randint(20, 3000) * 1000 for p in products}  # тиыны

        # себестоимость: 90 % товаров, у четверти — вторая версия
        versions = []
        start_day = (now - timedelta(days=args.days)).date()
        for p in products[: int(len(products) * 0.9)]:
            base = int(prices[p["id"]] * rnd.uniform(0.4, 0.8))
            versions.append(dict(id=uid(), shop_id=shop_id, product_id=p["id"], purchase_minor=base,
                                 delivery_to_warehouse_minor=5000, packaging_minor=2000, other_minor=0,
                                 marketing_minor=0, effective_from=None, source="manual", cancelled=False,
                                 created_at=now))
            if rnd.random() < 0.25:
                versions.append(dict(id=uid(), shop_id=shop_id, product_id=p["id"], purchase_minor=int(base * 1.1),
                                     delivery_to_warehouse_minor=5000, packaging_minor=2000, other_minor=0,
                                     marketing_minor=0, effective_from=start_day + timedelta(days=rnd.randint(100, 600)),
                                     source="manual", cancelled=False, created_at=now))
        c.execute(insert(ProductCostVersion.__table__), versions)
        c.execute(insert(CommissionPreset.__table__), [
            dict(id=uid(), shop_id=shop_id, category=cat, rate_bp=800 + 100 * (i % 5), effective_from=None,
                 source="manual", verified=True, demo=False) for i, cat in enumerate(cats)])
        c.execute(insert(TaxRate.__table__), [dict(id=uid(), shop_id=shop_id, rate_bp=300, effective_from=None,
                                                   created_at=now)])

        # заказы: 50 000 за 2 года, 1–3 позиции, статусы как у Kaspi
        orders, items, returns = [], [], []
        statuses = ["completed"] * 80 + ["cancelled"] * 8 + ["in_progress"] * 4 + ["pending"] * 3 + ["returned"] * 5
        pids = [p["id"] for p in products]
        weights = [1.0 / (1 + i * 0.01) for i in range(len(pids))]  # «длинный хвост»
        for n in range(args.orders):
            created = now - timedelta(seconds=rnd.randint(0, args.days * 86400))
            status = rnd.choice(statuses)
            oid = uid()
            completed = created + timedelta(days=rnd.randint(1, 5)) if status in ("completed", "returned") else None
            if completed and completed > now:
                completed = now
            orders.append(dict(id=oid, shop_id=shop_id, number=f"P{n:07d}", status=status, created_at=created,
                               completed_at=completed, in_delivery_at=None, kaspi_code=f"{700000000 + n}",
                               cancel_reason="BUYER_CANCELLATION_BY_MERCHANT" if status == "cancelled" else None))
            for pid in rnd.choices(pids, weights=weights, k=rnd.choice([1, 1, 1, 2, 2, 3])):
                iid = uid()
                qty = rnd.choice([1, 1, 1, 2, 3])
                items.append(dict(id=iid, order_id=oid, shop_id=shop_id, product_id=pid, qty=qty,
                                  unit_price_minor=prices[pid], buyer_delivery_minor=rnd.choice([None, 0, 99900]),
                                  commission_rate_bp=None))
                if status == "returned" or (status == "completed" and rnd.random() < 0.02):
                    returns.append(dict(id=uid(), item_id=iid, shop_id=shop_id, returned_qty=qty,
                                        confirmed_at=(completed or created) + timedelta(days=3),
                                        refund_minor=prices[pid] * qty, commission_returned_minor=None,
                                        delivery_returned_minor=None, reverse_delivery_minor=None,
                                        goods_sellable=rnd.choice([True, True, False, None])))
        for chunk in range(0, len(orders), 5000):
            c.execute(insert(Order.__table__), orders[chunk:chunk + 5000])
        for chunk in range(0, len(items), 5000):
            c.execute(insert(OrderItem.__table__), items[chunk:chunk + 5000])
        c.execute(insert(ReturnEvent.__table__), returns)

        # расходы: реклама и прочее помесячно, часть «% от оборота», часть — реклама конкретного товара
        expenses = []
        m = date(start_day.year, start_day.month, 1)
        while m <= now.date():
            nm = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
            expenses.append(dict(id=uid(), shop_id=shop_id, kind="ads", amount_minor=50_000_000, percent_bp=None,
                                 product_id=None, period_start=m, period_end=nm - timedelta(days=1), source="manual"))
            expenses.append(dict(id=uid(), shop_id=shop_id, kind="other", amount_minor=0, percent_bp=150,
                                 product_id=None, period_start=m, period_end=nm - timedelta(days=1), source="manual"))
            m = nm
        for p in rnd.sample(products, 20):
            expenses.append(dict(id=uid(), shop_id=shop_id, kind="ads", amount_minor=0, percent_bp=500,
                                 product_id=p["id"], period_start=start_day, period_end=now.date(), source="manual"))
        c.execute(insert(ExpenseEntry.__table__), expenses)

        # склад: у 75 % товаров есть инвентаризация 1 год назад, приходы
        moves, stocks = [], []
        for p in products[: int(len(products) * 0.75)]:
            at = now - timedelta(days=365)
            moves.append(dict(id=uid(), shop_id=shop_id, product_id=p["id"], kind="inventory", qty=rnd.randint(50, 500),
                              example=False, occurred_at=at, created_at=at))
            for _ in range(2):
                ra = now - timedelta(days=rnd.randint(1, 360))
                moves.append(dict(id=uid(), shop_id=shop_id, product_id=p["id"], kind="receipt",
                                  qty=rnd.randint(10, 100), example=False, occurred_at=ra, created_at=ra))
            stocks.append(dict(id=uid(), shop_id=shop_id, product_id=p["id"], qty=100, updated_at=at, delisted=False,
                               last_alert_level=None, buffer=0))
        c.execute(insert(StockMovement.__table__), moves)
        c.execute(insert(ProductStock.__table__), stocks)

    with DbSession(engine) as db:
        tokens = issue_tokens(db, user_id=user_id)
        db.commit()
    out = {"shop_id": shop_id, "user_id": user_id, "access_token": tokens["access_token"],
           "counts": {"products": len(products), "orders": len(orders), "items": len(items), "returns": len(returns),
                      "cost_versions": len(versions), "expenses": len(expenses), "stock_movements": len(moves)},
           "seconds": round(time.perf_counter() - t0, 1)}
    text = json.dumps(out, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(json.dumps({**out, "access_token": "<скрыт>"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
