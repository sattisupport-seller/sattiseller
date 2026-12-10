"""QA-PERF: первая загрузка Kaspi (этап 7 дней + догрузка 90 дней) на моке — время, число SQL-запросов и HTTP-вызовов.

Своя временная SQLite (create_all), реальный Kaspi не вызывается (tests/kaspi_mock.MockKaspi).
Запуск из папки server:  .venv\\Scripts\\python.exe tests/perf_qa/bench_kaspi_sync.py --orders 5000 --products 2000
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="satti-perfqa-kaspi-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(TMP / 'kaspi.db').as_posix()}"
os.environ["SATTI_DATA_DIR"] = str(TMP)
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--orders", type=int, default=5000)
    ap.add_argument("--products", type=int, default=2000)
    args = ap.parse_args()

    import psutil
    from sqlalchemy import event, func, select
    from sqlalchemy.orm import Session as DbSession

    from app import kaspi as kaspi_service
    from app.db import Base, engine
    from app.kaspi_client import KaspiClient
    from app.models import KaspiConnection, Order, OrderItem, Shop, User
    from tests.kaspi_mock import MockKaspi

    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)

    class IndexedMock(MockKaspi):
        def _entry_by_id(self, entry_id):  # тестовый мок ищет линейно — это не код продукта
            if not hasattr(self, "_idx"):
                self._idx = {r["id"]: r for rows in self.entries.values() for r in rows}
            return self._idx[entry_id]

    mock = IndexedMock()
    mock.generate(args.orders, now=now, days=90, products=args.products)
    http = {"n": 0}
    base_transport = mock.transport()

    import httpx

    class Counting(httpx.BaseTransport):
        def handle_request(self, request):
            http["n"] += 1
            return base_transport.handle_request(request)

    q = {"n": 0, "select": 0, "insert": 0, "update": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _count(conn, cursor, statement, *a):  # noqa: ANN001
        q["n"] += 1
        head = statement.lstrip()[:6].lower()
        if head in q:
            q[head] += 1

    with DbSession(engine) as db:
        user = User(email=f"perfqa-{uuid.uuid4().hex[:6]}@example.invalid")
        db.add(user)
        db.flush()
        shop = Shop(owner_user_id=user.id, name="PERF Kaspi", timezone="Asia/Almaty", language="ru")
        db.add(shop)
        db.commit()
        shop_id = shop.id
        db.add(KaspiConnection(shop_id=shop_id, seller_id="PERF", token_enc=kaspi_service.encrypt_token(mock.token),
                               price_key=uuid.uuid4().hex))
        db.commit()

    client = KaspiClient(mock.token, transport=Counting(), sleep=lambda s: None, min_interval=0)
    proc = psutil.Process()
    rss0 = proc.memory_info().rss
    with DbSession(engine) as db:
        q.update(n=0, select=0, insert=0, update=0)
        t0 = time.perf_counter()
        passes = 0
        while True:
            conn = db.get(KaspiConnection, shop_id)
            kaspi_service.sync(db, conn, client, now)
            passes += 1
            db.refresh(conn)
            if conn.backfill_done or passes > 500:
                break
        t_load = time.perf_counter() - t0
        first = dict(q)
        first_http = http["n"]
        orders = db.scalar(select(func.count()).select_from(Order).where(Order.shop_id == shop_id))
        items = db.scalar(select(func.count()).select_from(OrderItem).where(OrderItem.shop_id == shop_id))
        # повторная (инкрементальная) синхронизация без новых заказов
        q.update(n=0, select=0, insert=0, update=0)
        http["n"] = 0
        t1 = time.perf_counter()
        kaspi_service.sync(db, db.get(KaspiConnection, shop_id), client, now)
        t_inc = time.perf_counter() - t1
        inc = dict(q)
        inc_http = http["n"]
        print(f"Первая загрузка: {t_load:.1f} с, проходов {passes}; SQL {first['n']}; HTTP {first_http}; заказов {orders}",
              flush=True)
        # прайс-лист XML (его забирает Kaspi по расписанию): каталог продавца, склад PP1, инвентаризация у всех товаров
        from app.models import Product, StockMovement
        offers = "".join(f'<offer sku="{sku}"><model>{sku}</model><availabilities><availability available="yes" '
                         f'storeId="PP1"/></availabilities><price>1000</price></offer>'
                         for (sku,) in db.execute(select(Product.sku).where(Product.shop_id == shop_id)).all())
        kaspi_service.import_catalog(db, shop_id, (f'<kaspi_catalog xmlns="kaspiShopping"><company>P</company>'
                                                   f'<offers>{offers}</offers></kaspi_catalog>').encode(), now)
        kaspi_service.set_store_ids(db, shop_id, ["PP1"])
        from datetime import timedelta
        for (pid,) in db.execute(select(Product.id).where(Product.shop_id == shop_id)).all():
            db.add(StockMovement(shop_id=shop_id, product_id=pid, kind="inventory", qty=500,
                                 occurred_at=now - timedelta(days=100)))
        db.commit()
        q["n"] = 0
        t2 = time.perf_counter()
        kaspi_service.price_list_xml(db, db.get(Shop, shop_id), db.get(KaspiConnection, shop_id))
        t_xml = time.perf_counter() - t2
        xml_q = q["n"]
    rss1 = proc.memory_info().rss
    print(f"Мок: {args.orders} заказов за 90 дней, {args.products} товаров; в базе заказов {orders}, позиций {items}")
    print(f"Первая загрузка: {t_load:.1f} с, проходов sync {passes}; SQL {first['n']} "
          f"(select {first['select']}, insert {first['insert']}, update {first['update']}); "
          f"на заказ {first['n'] / max(orders, 1):.1f} SQL; HTTP {first_http}")
    print(f"Повторная синхронизация: {t_inc:.2f} с; SQL {inc['n']}; HTTP {inc_http}")
    print(f"Прайс-лист XML: {t_xml:.2f} с; SQL {xml_q}")
    print(f"RSS: {rss0 / 2**20:.0f} -> {rss1 / 2**20:.0f} МБ; база {TMP / 'kaspi.db'}")


if __name__ == "__main__":
    main()
