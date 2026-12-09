"""Проверка заказов реального магазина (5.12.2026, просьба владельца): все ли заказы проходят и верно завершаются.

  python scripts/orders_audit.py --db <kaspi_test.db> --log <журнал> [--no-sync] [--sample 60]

1. Снимок статусов до.
2. Как на сервере: синхронизация (раз в 15 мин) и ночная перепроверка открытых заказов (refresh_open_orders).
3. Независимая сверка с Kaspi напрямую (GET orders/{id}): заказы, открытые до прогона, изменившиеся, отменённые
   и выданные за 14 дней (выборка) — статус, дата выдачи, причина отмены, номер из кабинета.
4. Проверки базы на противоречия (выдан без даты выдачи, открытый дольше 14 дней, возврат без событий возврата…).
С Kaspi — только чтение. Токен и данные покупателей не печатаются.
"""

from __future__ import annotations

import argparse
import logging
import os
import random
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ALMATY = ZoneInfo("Asia/Almaty")
OPEN = ("pending", "in_progress")


def snapshot(db_path: str, shop_id: str) -> dict[str, dict]:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    rows = con.execute("select id, number, kaspi_code, status, created_at, completed_at, cancel_reason, in_delivery_at "
                       "from orders where shop_id = ?", (shop_id,)).fetchall()
    con.close()
    return {r["id"]: dict(r) for r in rows}


def _dt(v) -> datetime | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        d = v
    else:
        d = datetime.fromisoformat(str(v).replace(" ", "T"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _local(v) -> str:
    d = _dt(v)
    return d.astimezone(ALMATY).strftime("%d.%m %H:%M") if d else "—"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--no-sync", action="store_true")
    ap.add_argument("--sample", type=int, default=60)
    a = ap.parse_args()

    os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(a.db).resolve()).replace("\\", "/")
    os.environ.setdefault("KASPI_ENABLED", "1")
    logging.basicConfig(filename=a.log, level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from sqlalchemy import func, select

    from app.db import SessionLocal
    from app.kaspi import STATE_MAP, DEFAULT_STATUS, client_for
    from app.models import KaspiConnection, OrderItem, ReturnEvent
    from app.scheduler import run_kaspi_nightly_reread, run_kaspi_sync

    now = datetime.now(timezone.utc)
    # Только магазин с подключением Kaspi: в тестовой базе есть и демо-магазины с выдуманными заказами
    with SessionLocal() as s0:
        c0 = s0.scalars(select(KaspiConnection)).first()
        if c0 is None:
            print("Нет подключения Kaspi в базе")
            return 2
        shop_id = c0.shop_id
    before = snapshot(a.db, shop_id)
    print(f"До прогона: заказов {len(before)}; " + ", ".join(f"{k} {v}" for k, v in
                                                          Counter(o['status'] for o in before.values()).most_common()))

    db = SessionLocal()
    conn = db.scalars(select(KaspiConnection)).first()
    if conn is None:
        print("Нет подключения Kaspi в базе")
        return 2
    print(f"Подключение: статус {conn.status}; последняя синхронизация {_local(conn.last_sync_at)} (Алматы)")
    db.close()

    if not a.no_sync:
        t0 = datetime.now(timezone.utc)
        print("Синхронизация (как каждые 15 мин):", run_kaspi_sync(now))
        print("Ночная перепроверка открытых заказов:", run_kaspi_nightly_reread(now))
        print(f"  заняло {(datetime.now(timezone.utc) - t0).seconds} с")

    after = snapshot(a.db, shop_id)
    new_ids = set(after) - set(before)
    changed = {i for i in before if i in after and (before[i]["status"], before[i]["completed_at"])
               != (after[i]["status"], after[i]["completed_at"])}
    print(f"\nПосле: заказов {len(after)} (новых {len(new_ids)}); " + ", ".join(
        f"{k} {v}" for k, v in Counter(o['status'] for o in after.values()).most_common()))
    trans = Counter(f"{before[i]['status']} → {after[i]['status']}" for i in changed)
    print("Переходы статусов у прежних заказов:", dict(trans) or "нет")
    print("Новые заказы по статусам:", dict(Counter(after[i]["status"] for i in new_ids)) or "нет")

    # 3. Независимая сверка с Kaspi
    db = SessionLocal()
    conn = db.scalars(select(KaspiConnection)).first()
    client = client_for(conn)
    cutoff14 = now - timedelta(days=14)
    was_open = {i for i, o in before.items() if o["status"] in OPEN}
    recent_done = [i for i, o in after.items() if o["status"] in ("completed", "returned", "cancelled")
                   and _dt(o["created_at"]) >= cutoff14 and i not in was_open and i not in changed]
    random.seed(5)
    sample = set(random.sample(recent_done, min(a.sample, len(recent_done))))
    check_ids = was_open | changed | new_ids | sample
    mism: list[str] = []
    missing_in_kaspi: list[str] = []
    for oid in sorted(check_ids, key=lambda i: after[i]["created_at"]):
        o = after[oid]
        ko = client.order_by_id(o["number"])
        if ko is None:
            missing_in_kaspi.append(o["kaspi_code"] or o["number"])
            continue
        want = STATE_MAP.get(ko.state, DEFAULT_STATUS)
        num = o["kaspi_code"] or o["number"]
        problems = []
        if want != o["status"]:
            problems.append(f"статус у нас {o['status']}, в Kaspi {ko.state} ({want})")
        if ko.completed_ms and want in ("completed", "returned"):
            k_done = datetime.fromtimestamp(ko.completed_ms / 1000, timezone.utc)
            ours = _dt(o["completed_at"])
            if ours is None or abs((ours - k_done).total_seconds()) > 1:
                problems.append(f"дата выдачи у нас {_local(ours)}, в Kaspi {_local(k_done)}")
        if want == "cancelled" and (ko.cancel_reason or None) != (o["cancel_reason"] or None):
            problems.append(f"причина отмены у нас {o['cancel_reason']}, в Kaspi {ko.cancel_reason}")
        if ko.kaspi_code and ko.kaspi_code != o["kaspi_code"]:
            problems.append(f"номер у нас {o['kaspi_code']}, в Kaspi {ko.kaspi_code}")
        if problems:
            mism.append(f"№ {num} (создан {_local(o['created_at'])}): " + "; ".join(problems))
    # Заказ 1167823924: вернулся ли в список заказов Kaspi (30.11 пропал из списка, но находился по id)
    target = next((o for o in after.values() if o["kaspi_code"] == "1167823924"), None)
    in_list = None
    if target:
        c = _dt(target["created_at"])
        since = int((c - timedelta(hours=12)).timestamp() * 1000)
        until = int((c + timedelta(hours=12)).timestamp() * 1000)
        found, page = False, 0
        while page < 20:
            items, _total = client.list_orders_page(since, page, until)
            if any(k.code == target["number"] for k in items):
                found = True
                break
            if not items:
                break
            page += 1
        in_list = found
    client.close()

    print(f"\nСверка с Kaspi напрямую: проверено {len(check_ids)} заказов "
          f"(были открыты {len(was_open)}, изменились {len(changed)}, новые {len(new_ids)}, выборка завершённых за 14 дней {len(sample)})")
    print(f"  расхождений: {len(mism)}")
    for m in mism:
        print("   -", m)
    if missing_in_kaspi:
        print(f"  Kaspi не нашёл по id: {len(missing_in_kaspi)} — {', '.join(missing_in_kaspi[:10])}")
    if target is not None:
        print(f"  Заказ 1167823924 в списке заказов Kaspi: {'да, вернулся' if in_list else 'нет (по-прежнему только по id)'}; "
              f"у нас — {target['status']}, выдан {_local(target['completed_at'])}")

    # 4. Проверки базы
    print("\nПроверки базы:")
    issues = 0

    def report(title: str, rows: list[str]) -> None:
        nonlocal issues
        mark = "ОК " if not rows else "!! "
        print(f"  {mark}{title}: {len(rows)}" + (" — " + ", ".join(rows[:8]) if rows else ""))
        issues += bool(rows)

    num = lambda o: o["kaspi_code"] or o["number"]  # noqa: E731
    report("выдан/возврат без даты выдачи", [num(o) for o in after.values()
                                              if o["status"] in ("completed", "returned") and not o["completed_at"]])
    report("дата выдачи раньше создания", [num(o) for o in after.values()
                                          if o["completed_at"] and _dt(o["completed_at"]) < _dt(o["created_at"])])
    report("дата выдачи в будущем", [num(o) for o in after.values()
                                    if o["completed_at"] and _dt(o["completed_at"]) > now + timedelta(minutes=5)])
    stuck = [f"{num(o)} ({_local(o['created_at'])}, {o['status']})" for o in after.values()
             if o["status"] in OPEN and _dt(o["created_at"]) < now - timedelta(days=14)]
    report("открыт дольше 14 дней", stuck)
    report("отменён без причины", [num(o) for o in after.values() if o["status"] == "cancelled" and not o["cancel_reason"]])
    report("без номера из кабинета", [o["number"][:12] for o in after.values() if not o["kaspi_code"]])
    dup = [k for k, v in Counter(o["kaspi_code"] for o in after.values() if o["kaspi_code"]).items() if v > 1]
    report("номер из кабинета повторяется", dup)
    item_cnt = dict(db.execute(select(OrderItem.order_id, func.count()).group_by(OrderItem.order_id)).all())
    report("не отменён, но без позиций", [num(o) for i, o in after.items()
                                          if o["status"] != "cancelled" and not item_cnt.get(i)])
    ret_rows = db.execute(select(OrderItem.order_id, func.sum(OrderItem.qty)).group_by(OrderItem.order_id)).all()
    qty = dict(ret_rows)
    returned_qty = dict(db.execute(select(OrderItem.order_id, func.sum(ReturnEvent.returned_qty))
                                   .join(ReturnEvent, ReturnEvent.item_id == OrderItem.id)
                                   .group_by(OrderItem.order_id)).all())
    report("возврат, но возвращено не всё", [num(o) for i, o in after.items()
                                             if o["status"] == "returned" and (returned_qty.get(i) or 0) < (qty.get(i) or 0)])
    report("не возврат, но есть события возврата", [num(o) for i, o in after.items()
                                                    if o["status"] not in ("returned", "partial_return")
                                                    and returned_qty.get(i)])
    db.close()
    print(f"\nИтог: расхождений с Kaspi {len(mism)}, проблем в базе {issues}")
    return 0 if not mism and not issues else 1


if __name__ == "__main__":
    sys.exit(main())
