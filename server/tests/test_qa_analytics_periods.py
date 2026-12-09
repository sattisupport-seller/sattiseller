"""QA-аудит (10.12.2026): аналитика по периодам — независимый пересчёт на синтетических данных.

Только чистые функции (periods.resolve, reports.build_facts / metrics_for / product_stats / overview / expenses_in),
без базы. Эталон считается здесь своим кодом (целые тиыны, ROUND_HALF_UP), а не функциями приложения.
Баги отмечены xfail(strict=True) с номером QA-AN-n (см. QA_AUDIT/ANALYTICS_AUDIT.md).
"""

from __future__ import annotations

import random
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

from app.periods import Period, PeriodError, resolve, today_in
from app.reports import ShopData, build_facts, expenses_in, metrics_for, overview, product_stats, sales_for

UTC = timezone.utc
ALMATY = ZoneInfo("Asia/Almaty")


# ---------- синтетический магазин ----------

def _shop(tz: str = "Asia/Almaty"):
    return NS(id="qa-shop", vat_payer=False, timezone=tz, presentation_mode=False)


def _product(pid: str, cat: str = "QA"):
    return NS(id=pid, sku=pid, name=f"Товар {pid}", category=cat)


_vid = 0


def _version(cost: int, eff: date | None = None):
    global _vid
    _vid += 1
    return NS(id=f"v{_vid}", landed_unit_minor=cost, purchase_minor=cost, delivery_to_warehouse_minor=0,
              packaging_minor=0, other_minor=0, marketing_minor=0, effective_from=eff,
              created_at=datetime(2020, 1, 1, tzinfo=UTC) + timedelta(seconds=_vid), source="manual")


def _preset(rate_bp: int, cat: str = "QA"):
    return NS(category=cat, rate_bp=rate_bp, effective_from=None, demo=False, source="manual")


def _ret(qty: int, at: datetime, refund: int, comm_back: int, del_back: int = 0, reverse: int = 0,
         sellable: bool | None = True):
    return NS(returned_qty=qty, confirmed_at=at, refund_minor=refund, commission_returned_minor=comm_back,
              delivery_returned_minor=del_back, reverse_delivery_minor=reverse, goods_sellable=sellable)


def _item(pid: str, qty: int, price: int, delivery: int = 0, returns=()):
    return NS(product_id=pid, qty=qty, unit_price_minor=price, buyer_delivery_minor=delivery,
              commission_rate_bp=None, returns=list(returns))


_oid = 0


def _order(status: str, created: datetime, completed: datetime | None, items):
    global _oid
    _oid += 1
    return NS(id=f"o{_oid}", number=str(1000 + _oid), kaspi_code=None, status=status, created_at=created,
              completed_at=completed, in_delivery_at=None, cancel_reason=None, items=list(items))


def _data(products, versions, orders, rate_bp=1000, expenses=(), tz="Asia/Almaty") -> ShopData:
    return ShopData(_shop(tz), ZoneInfo(tz), {p.id: p for p in products},
                    {pid: sorted(v, key=lambda x: (x.effective_from or date.min, x.created_at))
                     for pid, v in versions.items()},
                    {"QA": [_preset(rate_bp)]}, list(orders), list(expenses), [])


# ---------- независимый эталон ----------

def _rhu(num: int, den: int) -> int:
    """ROUND_HALF_UP для целых (знак учитывается)."""
    if den < 0:
        num, den = -num, -den
    q, r = divmod(abs(num), den)
    if 2 * r >= den:
        q += 1
    return q if num >= 0 else -q


def _cost_on(versions, day):
    best = None
    for v in sorted(versions, key=lambda x: (x.effective_from or date.min, x.created_at)):
        if v.effective_from is None or v.effective_from <= day:
            best = v.landed_unit_minor
    return best


def oracle(data: ShopData, start: date, end: date, tz=ALMATY) -> dict:
    """Метрики периода по ТЗ 6.4/6.5: продажа — по дню completed_at, возврат — по дню подтверждения,
    заказы и отмены — по дню создания; всё в часовом поясе магазина."""
    rate = data.presets["QA"][0].rate_bp
    out = defaultdict(int)
    per_product = defaultdict(lambda: defaultdict(int))
    for o in data.orders:
        cday = o.created_at.astimezone(tz).date()
        if start <= cday <= end:
            out["orders"] += 1
            if o.status == "cancelled":
                out["cancelled"] += 1
        if o.status not in ("completed", "returned", "partial_return"):
            continue
        sday = o.completed_at.astimezone(tz).date()
        for it in o.items:
            cost = _cost_on(data.versions.get(it.product_id, []), sday)
            gross = it.unit_price_minor * it.qty
            commission = _rhu(gross * rate, 10_000)
            complete = cost is not None and all(r.goods_sellable is not None for r in it.returns)
            pp = per_product[it.product_id]
            if start <= sday <= end:
                out["net"] += gross
                out["units"] += it.qty
                pp["net"] += gross
                pp["sold"] += it.qty
                if complete:
                    profit = gross - cost * it.qty - commission - it.buyer_delivery_minor
                    out["net_c"] += gross
                    out["profit"] += profit
                    pp["profit"] += profit
            for r in it.returns:
                rday = r.confirmed_at.astimezone(tz).date()
                if not (start <= rday <= end):
                    continue
                out["returns"] += 1
                out["net"] -= r.refund_minor
                pp["net"] -= r.refund_minor
                pp["returned"] += r.returned_qty
                if complete:
                    delta = (-r.refund_minor + (cost * r.returned_qty if r.goods_sellable else 0)
                             + r.commission_returned_minor - (r.reverse_delivery_minor - r.delivery_returned_minor))
                    out["net_c"] -= r.refund_minor
                    out["profit"] += delta
                    pp["profit"] += delta
    out["coverage_bp"] = _rhu(out["net_c"] * 10_000, out["net"]) if out["net"] > 0 else 0
    return {"totals": dict(out), "products": {k: dict(v) for k, v in per_product.items()}}


def _check(m, exp):
    t = exp["totals"]
    got = {"orders": m.orders_count, "cancelled": m.cancelled_count, "returns": m.returns_count,
           "net": m.net_sales, "net_c": m.net_complete, "profit": m.profit, "units": m.units_sold,
           "coverage_bp": m.coverage_bp}
    want = {k: t.get(k, 0) for k in got}
    assert got == want


def _at(y, mo, d, h=12, mi=0, s=0, us=0):
    return datetime(y, mo, d, h, mi, s, us, tzinfo=UTC)


# ---------- 1. Границы периодов: местная полночь Алматы против UTC ----------

def test_today_switches_at_almaty_midnight_not_utc():
    # 2026-12-09 18:59:59 UTC = 23:59:59 в Алматы (UTC+5); 19:00 UTC = 00:00 следующего дня
    assert today_in("Asia/Almaty", _at(2026, 12, 9, 18, 59, 59, 999_999)) == date(2026, 12, 9)
    assert today_in("Asia/Almaty", _at(2026, 12, 9, 19, 0, 0)) == date(2026, 12, 10)
    assert resolve("today", "Asia/Almaty", _at(2026, 12, 9, 19)) == Period(date(2026, 12, 10), date(2026, 12, 10))


def test_sale_at_local_midnight_belongs_to_new_local_day():
    p = _product("A")
    before = _order("completed", _at(2026, 12, 9, 18, 59, 59), _at(2026, 12, 9, 18, 59, 59, 999_999),
                    [_item("A", 1, 10_000)])
    after = _order("completed", _at(2026, 12, 9, 19), _at(2026, 12, 9, 19), [_item("A", 1, 20_000)])
    data = _data([p], {"A": [_version(1_000)]}, [before, after])
    facts = build_facts(data)
    d9 = metrics_for(facts, data.orders, data.tz, Period(date(2026, 12, 9), date(2026, 12, 9)))
    d10 = metrics_for(facts, data.orders, data.tz, Period(date(2026, 12, 10), date(2026, 12, 10)))
    assert (d9.net_sales, d10.net_sales) == (10_000, 20_000)
    assert (d9.orders_count, d10.orders_count) == (1, 1)


def test_year_boundary_and_leap_day_local_midnight():
    p = _product("A")
    nye = _order("completed", _at(2027, 12, 31, 18, 30), _at(2027, 12, 31, 19, 0), [_item("A", 1, 5_000)])
    leap = _order("completed", _at(2028, 2, 28, 19, 0), _at(2028, 2, 28, 19, 0), [_item("A", 2, 3_000)])
    data = _data([p], {"A": [_version(100)]}, [nye, leap])
    facts = build_facts(data)
    y2027 = metrics_for(facts, data.orders, data.tz, Period(date(2027, 12, 1), date(2027, 12, 31)))
    jan = metrics_for(facts, data.orders, data.tz, Period(date(2028, 1, 1), date(2028, 1, 31)))
    leapday = metrics_for(facts, data.orders, data.tz, Period(date(2028, 2, 29), date(2028, 2, 29)))
    assert y2027.net_sales == 0 and y2027.orders_count == 1  # создан 31.12 23:30, выдан 01.01 00:00 по Алматы
    assert jan.net_sales == 5_000 and jan.orders_count == 0
    assert leapday.net_sales == 6_000 and leapday.units_sold == 2


@pytest.mark.parametrize("now, expected", [
    (_at(2028, 3, 1, 6), (date(2028, 2, 1), date(2028, 2, 29))),  # високосный февраль
    (_at(2027, 3, 1, 6), (date(2027, 2, 1), date(2027, 2, 28))),
    (_at(2027, 1, 10), (date(2026, 12, 1), date(2026, 12, 31))),  # через границу года
    (_at(2026, 5, 31, 18, 59), (date(2026, 4, 1), date(2026, 4, 30))),  # 23:59 31 мая по Алматы
    (_at(2026, 5, 31, 19, 0), (date(2026, 5, 1), date(2026, 5, 31))),  # 00:00 1 июня по Алматы
])
def test_previous_month_handles_28_29_30_31_and_year(now, expected):
    p = resolve("previous_month", "Asia/Almaty", now)
    assert (p.start, p.end) == expected


def test_this_month_yesterday_previous_week_presets():
    leap = _at(2028, 2, 29, 10)
    assert resolve("this_month", "Asia/Almaty", leap) == Period(date(2028, 2, 1), date(2028, 2, 29))
    assert resolve("yesterday", "Asia/Almaty", _at(2027, 1, 1, 3)) == Period(date(2026, 12, 31), date(2026, 12, 31))
    # 2027-01-03 — воскресенье; прошлая неделя пн 21.12 – вс 27.12.2026
    assert resolve("previous_week", "Asia/Almaty", _at(2027, 1, 3, 10)) == Period(date(2026, 12, 21), date(2026, 12, 27))
    # 2027-01-04 — понедельник; прошлая неделя пн 28.12.2026 – вс 03.01.2027
    assert resolve("previous_week", "Asia/Almaty", _at(2027, 1, 4, 10)) == Period(date(2026, 12, 28), date(2027, 1, 3))
    assert resolve("7d", "Asia/Almaty", _at(2028, 3, 2, 10)) == Period(date(2028, 2, 25), date(2028, 3, 2))
    assert resolve("90d", "Asia/Almaty", _at(2028, 3, 2, 10)).days == 90


def test_previous_equal_period_lengths():
    assert Period(date(2028, 3, 1), date(2028, 3, 31)).previous_equal() == Period(date(2028, 1, 30), date(2028, 2, 29))
    assert Period(date(2027, 1, 1), date(2027, 1, 7)).previous_equal() == Period(date(2026, 12, 25), date(2026, 12, 31))
    p = Period(date(2028, 2, 1), date(2028, 2, 29))
    assert p.previous_equal().days == p.days == 29


def test_custom_period_validation():
    with pytest.raises(PeriodError):
        resolve("2027-02-29..2027-03-01", "Asia/Almaty", _at(2027, 6, 1))  # 29.02.2027 не существует
    with pytest.raises(PeriodError):
        resolve("2027-03-02..2027-03-01", "Asia/Almaty", _at(2027, 6, 1))
    assert resolve("2028-02-29..2028-02-29", "Asia/Almaty", _at(2028, 6, 1)).days == 1
    assert resolve("2028-01-01..2028-12-31", "Asia/Almaty", _at(2029, 1, 5)).days == 366  # високосный год целиком


@pytest.mark.xfail(strict=True, reason="QA-AN-3: свой период длиной 367 дней принимается (проверка (end-start).days > 366)")
def test_custom_period_longer_than_366_days_rejected():
    with pytest.raises(PeriodError):
        resolve("2027-01-01..2028-01-02", "Asia/Almaty", _at(2028, 6, 1))  # 367 дней


@pytest.mark.xfail(strict=True, reason="QA-AN-2: свой период с датами в будущем принимается сервером")
def test_custom_period_in_future_rejected():
    with pytest.raises(PeriodError):
        resolve("2026-12-01..2027-01-31", "Asia/Almaty", _at(2026, 12, 10))


# ---------- 2. Созданные / выданные / отменённые / возвращённые: в какой период ----------

def test_created_completed_cancelled_returned_attribution():
    a = _product("A")
    # создан в ноябре, выдан в декабре, возврат в январе
    o1 = _order("partial_return", _at(2026, 11, 30, 10), _at(2026, 12, 2, 10), [
        _item("A", 2, 50_000, delivery=1_000, returns=[_ret(1, _at(2027, 1, 5), 50_000, 5_000, 0, 700, True)])])
    o2 = _order("cancelled", _at(2026, 12, 3, 10), None, [_item("A", 1, 40_000)])
    o3 = _order("in_progress", _at(2026, 12, 4, 10), None, [_item("A", 1, 30_000)])
    data = _data([a], {"A": [_version(20_000)]}, [o1, o2, o3])
    facts = build_facts(data)
    nov = metrics_for(facts, data.orders, data.tz, Period(date(2026, 11, 1), date(2026, 11, 30)))
    dec = metrics_for(facts, data.orders, data.tz, Period(date(2026, 12, 1), date(2026, 12, 31)))
    jan = metrics_for(facts, data.orders, data.tz, Period(date(2027, 1, 1), date(2027, 1, 31)))
    # ноябрь: заказ создан, продаж нет
    assert (nov.orders_count, nov.net_sales, nov.orders_sum) == (1, 0, 100_000)
    # декабрь: продажа 100 000, отмена и открытый заказ только в «заказах»
    assert (dec.orders_count, dec.cancelled_count, dec.net_sales) == (2, 1, 100_000)
    assert dec.profit == 100_000 - 40_000 - 10_000 - 1_000
    # январь: только возврат; прибыль = −50 000 + 20 000 + 5 000 − 700
    assert (jan.returns_count, jan.net_sales, jan.profit) == (1, -50_000, -25_700)
    # прошлый период не пересчитан
    assert dec.net_sales == 100_000


def test_empty_period_is_all_zero():
    data = _data([_product("A")], {}, [])
    m = metrics_for(build_facts(data), data.orders, data.tz, Period(date(2026, 1, 1), date(2026, 1, 31)))
    assert (m.orders_count, m.net_sales, m.profit, m.coverage_bp, m.margin_bp) == (0, 0, 0, 0, 0)
    ov = overview(data, build_facts(data), Period(date(2026, 1, 1), date(2026, 1, 31)), _at(2026, 2, 1))
    assert ov["kpi"]["net_sales_delta_bp"] is None and ov["kpi"]["profit_delta_bp"] is None
    assert len(ov["series"]["days"]) == 31 and set(ov["series"]["sales"]) == {0}


def test_unknown_cost_is_not_zero_and_coverage_shown():
    a, b = _product("A"), _product("B")
    o = _order("completed", _at(2026, 6, 1), _at(2026, 6, 1), [_item("A", 1, 60_000), _item("B", 1, 40_000)])
    data = _data([a, b], {"A": [_version(10_000)]}, [o])
    facts = build_facts(data)
    m = metrics_for(facts, data.orders, data.tz, Period(date(2026, 6, 1), date(2026, 6, 1)))
    assert m.net_sales == 100_000 and m.net_complete == 60_000
    assert m.coverage_bp == 6_000
    assert m.profit == 60_000 - 10_000 - 6_000  # B не входит как нулевая себестоимость
    stats = product_stats(data, facts, Period(date(2026, 6, 1), date(2026, 6, 1)))
    assert stats["B"].profit is None and stats["B"].net_sales == 40_000


def test_cost_version_by_sale_date_and_return_uses_sale_cost():
    """Себестоимость — версия на дату продажи (не FIFO); возврат годного товара возвращает себестоимость продажи."""
    a = _product("A")
    v_old, v_new = _version(10_000, None), _version(15_000, date(2026, 6, 15))
    o1 = _order("returned", _at(2026, 6, 10), _at(2026, 6, 14, 18, 59),  # 23:59 14.06 по Алматы — старая цена
                [_item("A", 1, 30_000, returns=[_ret(1, _at(2026, 6, 20), 30_000, 3_000, 0, 0, True)])])
    o2 = _order("completed", _at(2026, 6, 10), _at(2026, 6, 14, 19, 0), [_item("A", 1, 30_000)])  # 00:00 15.06
    data = _data([a], {"A": [v_old, v_new]}, [o1, o2])
    facts = build_facts(data)
    assert [f.unit_cost for f in facts] == [10_000, 15_000]
    june = metrics_for(facts, data.orders, data.tz, Period(date(2026, 6, 1), date(2026, 6, 30)))
    # 2 продажи: (30000-10000-3000) + (30000-15000-3000) = 29 000; возврат: −30000 + 10000 + 3000 = −17 000
    assert june.profit == 29_000 - 17_000


# ---------- 3. Случайный набор с эталоном: день / неделя / месяц / свой период; суммы по дням и товарам ----------

def _random_shop(seed: int, n_orders: int = 400):
    rnd = random.Random(seed)
    products = [_product(c) for c in "ABCD"]
    versions = {"A": [_version(7_000)], "B": [_version(12_000), _version(13_500, date(2028, 1, 15))],
                "C": [_version(2_000, date(2028, 2, 1))]}  # C без себестоимости до 01.02.2028; D — никогда
    start = datetime(2027, 12, 1, tzinfo=UTC)
    orders = []
    for _ in range(n_orders):
        created = start + timedelta(minutes=rnd.randrange(0, 60 * 24 * 120))
        status = rnd.choices(["completed", "cancelled", "in_progress", "partial_return", "returned"],
                             [70, 10, 5, 10, 5])[0]
        completed = created + timedelta(minutes=rnd.randrange(0, 60 * 24 * 5)) if status not in (
            "cancelled", "in_progress") else None
        items = []
        for pid in rnd.sample("ABCD", rnd.randint(1, 2)):
            qty = rnd.randint(1, 3)
            price = rnd.randrange(1_000_00, 50_000_00, 50)
            rets = []
            if status in ("partial_return", "returned"):
                rq = qty if status == "returned" else rnd.randint(1, qty)
                rets.append(_ret(rq, completed + timedelta(hours=rnd.randrange(1, 24 * 20)), price * rq,
                                 _rhu(price * rq * 1000, 10_000), rnd.choice([0, 500]), rnd.choice([0, 700]),
                                 rnd.choice([True, False])))
            items.append(_item(pid, qty, price, delivery=rnd.choice([0, 999, 1_500_00]), returns=rets))
        orders.append(_order(status, created, completed, items))
    orders.sort(key=lambda o: o.created_at)
    return _data(products, versions, orders)


def _periods():
    out = [Period(date(2028, 2, 29), date(2028, 2, 29)), Period(date(2027, 12, 31), date(2027, 12, 31)),
           Period(date(2028, 1, 1), date(2028, 1, 1))]
    out += [Period(date(2027, 12, 27) + timedelta(weeks=i), date(2028, 1, 2) + timedelta(weeks=i)) for i in range(12)]
    out += [Period(date(2027, 12, 1), date(2027, 12, 31)), Period(date(2028, 1, 1), date(2028, 1, 31)),
            Period(date(2028, 2, 1), date(2028, 2, 29)), Period(date(2028, 3, 1), date(2028, 3, 31)),
            Period(date(2027, 12, 15), date(2028, 3, 10)), Period(date(2027, 1, 1), date(2027, 12, 31))]
    return out


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_metrics_match_independent_oracle_for_many_periods(seed):
    data = _random_shop(seed)
    facts = build_facts(data)
    for p in _periods():
        _check(metrics_for(facts, data.orders, data.tz, p), oracle(data, p.start, p.end))


@pytest.mark.parametrize("seed", [4, 5])
def test_daily_sums_equal_period_total_and_products_sum_to_total(seed):
    data = _random_shop(seed)
    facts = build_facts(data)
    month = Period(date(2028, 2, 1), date(2028, 2, 29))
    total = metrics_for(facts, data.orders, data.tz, month)
    days = [metrics_for(facts, data.orders, data.tz, Period(d, d))
            for d in (month.start + timedelta(days=i) for i in range(month.days))]
    for field in ("orders_count", "cancelled_count", "returns_count", "net_sales", "net_complete", "profit",
                  "units_sold"):
        assert sum(getattr(d, field) for d in days) == getattr(total, field), field
    # ряд графика = KPI
    ov = overview(data, facts, month, _at(2028, 3, 1))
    assert sum(ov["series"]["sales"]) == ov["kpi"]["net_sales_minor"] == total.net_sales
    assert sum(ov["series"]["profit"]) == ov["kpi"]["profit_minor"] == total.profit  # расходов нет
    assert len(ov["series"]["days"]) == 29 and ov["series"]["days"][-1] == "2028-02-29"
    # товары: сумма = итог (реклама не задана)
    stats = product_stats(data, facts, month)
    assert sum(s.net_sales for s in stats.values()) == total.net_sales
    assert sum(s.sold_qty for s in stats.values()) == total.units_sold
    assert sum(s.profit for s in stats.values() if s.profit is not None) == total.profit
    exp = oracle(data, month.start, month.end)["products"]
    for pid, s in stats.items():
        e = exp.get(pid, {})
        assert (s.net_sales, s.sold_qty, s.returned_qty) == (e.get("net", 0), e.get("sold", 0), e.get("returned", 0))
    assert stats["D"].profit is None  # себестоимость неизвестна — не ноль


def test_comparison_with_previous_period():
    data = _random_shop(7)
    facts = build_facts(data)
    cur = Period(date(2028, 2, 1), date(2028, 2, 29))
    prev = Period(date(2028, 1, 3), date(2028, 1, 31))  # равный предыдущий: 29 дней
    ov = overview(data, facts, cur, _at(2028, 3, 1))
    assert ov["comparison_period"] == {"from": prev.start.isoformat(), "to": prev.end.isoformat()}
    e_cur, e_prev = oracle(data, cur.start, cur.end)["totals"], oracle(data, prev.start, prev.end)["totals"]
    assert ov["kpi"]["net_sales_delta_bp"] == _rhu((e_cur["net"] - e_prev["net"]) * 10_000, abs(e_prev["net"]))
    assert ov["kpi"]["orders_delta"] == e_cur["orders"] - e_prev["orders"]
    assert sum(ov["series"]["prev_sales"]) == e_prev["net"]
    assert ov["is_today_in_period"] is False


def test_profit_delta_compares_whole_complete_sets_not_products_complete_in_both():
    """Документирует текущее поведение (см. «Требует решения владельца»): ТЗ 6.5 — «сравнение периодов по товарам,
    у которых данные полные в обоих периодах»; KPI «прибыль, дельта» на Обзоре сравнивает полные наборы целиком."""
    a, c = _product("A"), _product("C")
    jan = [_order("completed", _at(2028, 1, 10), _at(2028, 1, 10), [_item("A", 1, 10_000)]),
           _order("completed", _at(2028, 1, 10), _at(2028, 1, 10), [_item("C", 1, 100_000)])]  # C без себестоимости
    feb = [_order("completed", _at(2028, 2, 10), _at(2028, 2, 10), [_item("A", 1, 10_000)]),
           _order("completed", _at(2028, 2, 10), _at(2028, 2, 10), [_item("C", 1, 100_000)])]
    data = _data([a, c], {"A": [_version(5_000)], "C": [_version(10_000, date(2028, 2, 1))]}, jan + feb)
    facts = build_facts(data)
    ov = overview(data, facts, Period(date(2028, 2, 1), date(2028, 2, 29)), _at(2028, 3, 1))
    # прибыль A одинакова (4 000) в обоих месяцах; рост +2 150 % — только за счёт C, у которого в январе нет данных
    assert ov["kpi"]["profit_delta_bp"] == _rhu((4_000 + 80_000 - 4_000) * 10_000, 4_000)


# ---------- 4. Расходы магазина по дням ----------

@pytest.mark.xfail(strict=True, reason="QA-AN-4: расход делится по дням без «остатка на последний день» (ТЗ 6.5): "
                                       "сумма по дням/неделям ≠ сумме расхода")
def test_expense_split_by_days_sums_to_amount():
    e = NS(kind="other", amount_minor=100_000, percent_bp=None, product_id=None,
           period_start=date(2028, 2, 1), period_end=date(2028, 2, 7))  # 1 000 ₸ за 7 дней
    by_day = [expenses_in([e], Period(d, d))["other"] for d in (date(2028, 2, 1) + timedelta(days=i) for i in range(7))]
    assert sum(by_day) == 100_000, by_day


def test_expense_whole_period_equals_amount_and_outside_is_zero():
    e = NS(kind="ads", amount_minor=100_000, percent_bp=None, product_id=None,
           period_start=date(2028, 2, 1), period_end=date(2028, 2, 7))
    assert expenses_in([e], Period(date(2028, 1, 1), date(2028, 3, 31)))["ads"] == 100_000
    assert expenses_in([e], Period(date(2028, 2, 8), date(2028, 2, 29)))["ads"] == 0


# ---------- 5. Длинный период: производительность ----------

def test_long_period_366_days_is_fast():
    data = _random_shop(11, n_orders=0)
    rnd = random.Random(11)
    start = datetime(2027, 3, 1, tzinfo=UTC)
    orders = []
    for _ in range(15_000):
        created = start + timedelta(minutes=rnd.randrange(0, 60 * 24 * 366))
        orders.append(_order("completed", created, created + timedelta(hours=5),
                             [_item(rnd.choice("ABCD"), 1, rnd.randrange(1_000_00, 9_000_00, 100))]))
    orders.sort(key=lambda o: o.created_at)
    data.orders = orders
    data.expenses = [NS(kind="ads", amount_minor=0, percent_bp=500, product_id=None, period_start=date(2027, 3, 1),
                        period_end=date(2028, 2, 29))]
    facts = build_facts(data)
    p = Period(date(2027, 3, 1), date(2028, 2, 29))
    t0 = time.perf_counter()
    ov = overview(data, facts, p, _at(2028, 3, 1))
    elapsed = time.perf_counter() - t0
    assert len(ov["series"]["days"]) == 366
    assert ov["kpi"]["net_sales_minor"] == oracle(data, p.start, p.end)["totals"]["net"]
    assert elapsed < 5.0, elapsed
    # «% от оборота» — 5 % от чистых продаж периода
    assert sales_for(data, facts)(p) == ov["kpi"]["net_sales_minor"]
