"""QA-FIN (независимый аудит, 10.12.2026): отчёты на синтетических данных магазина против эталона.

Данные магазина собираются прямо в ShopData (простые объекты, как их делает reports.load_plain), без БД.
Эталон — tests/test_qa_fin_reference.py (свой код на Fraction). Ошибки — xfail(strict=True, "QA-FIN-<n>").
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

from tests.test_qa_fin_reference import T, ref_bp, ref_net, ref_net_rate, ref_round

ALMATY = ZoneInfo("Asia/Almaty")
P_START, P_END = date(2026, 11, 1), date(2026, 11, 14)


def at(day: date, hour: int = 12, minute: int = 0) -> datetime:
    """Местное время Алматы → UTC (как хранится в БД)."""
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=ALMATY).astimezone(timezone.utc)


class Shop:
    """Сборщик ShopData из простых объектов."""

    def __init__(self, vat_payer: bool = False):
        self.shop = NS(id="S1", vat_payer=vat_payer, timezone="Asia/Almaty", presentation_mode=False)
        self.products: dict = {}
        self.versions: dict = {}
        self.presets: dict = {}
        self.orders: list = []
        self.expenses: list = []
        self.tax_rates: list = []
        self._n = 0

    def product(self, pid: str, category: str = "cat", cost: int | None = None, eff: date | None = None,
                packaging: int = 0):
        self.products[pid] = NS(id=pid, sku=pid, name=f"Товар {pid}", category=category)
        if cost is not None:
            self.cost(pid, cost, eff, packaging=packaging)
        return self

    def cost(self, pid: str, cost: int, eff: date | None = None, packaging: int = 0, created: int = 0):
        v = NS(product_id=pid, effective_from=eff, created_at=datetime(2026, 1, 1, tzinfo=timezone.utc)
               + timedelta(seconds=created), purchase_minor=cost - packaging, delivery_to_warehouse_minor=0,
               packaging_minor=packaging, other_minor=0, marketing_minor=0, landed_unit_minor=cost, source="manual",
               id=f"v{len(self.versions.get(pid, []))}{pid}")
        self.versions.setdefault(pid, []).append(v)
        self.versions[pid].sort(key=lambda v: (v.effective_from or date.min, v.created_at))

    def rate(self, category: str, bp: int, eff: date | None = None):
        self.presets.setdefault(category, []).append(NS(category=category, rate_bp=bp, effective_from=eff,
                                                         demo=False, source="manual"))
        self.presets[category].sort(key=lambda p: p.effective_from or date.min)
        return self

    def tax(self, bp: int | None, eff: date | None = None):
        self.tax_rates.append(NS(rate_bp=bp, effective_from=eff,
                                 created_at=datetime(2026, 1, 1, tzinfo=timezone.utc)
                                 + timedelta(seconds=len(self.tax_rates))))
        self.tax_rates.sort(key=lambda t: (t.effective_from or date.min, t.created_at))
        return self

    def order(self, status: str, created: datetime, completed: datetime | None, lines: list[dict],
              in_delivery_at: datetime | None = None):
        self._n += 1
        oid = f"O{self._n}"
        items = []
        for i, ln in enumerate(lines):
            rets = [NS(returned_qty=r.get("qty", 1), confirmed_at=r["at"], refund_minor=r.get("refund"),
                       commission_returned_minor=r.get("comm"), delivery_returned_minor=r.get("deliv", 0),
                       reverse_delivery_minor=r.get("reverse", 0), goods_sellable=r.get("sellable", True))
                    for r in ln.get("returns", [])]
            items.append(NS(id=f"{oid}-{i}", product_id=ln["pid"], qty=ln["qty"], unit_price_minor=ln["price"],
                            buyer_delivery_minor=ln.get("delivery", 0), commission_rate_bp=ln.get("rate"),
                            returns=rets))
        self.orders.append(NS(id=oid, number=oid, kaspi_code=None, status=status, created_at=created,
                              completed_at=completed, in_delivery_at=in_delivery_at, cancel_reason=None,
                              items=items))
        return self

    def expense(self, kind: str, start: date, end: date, amount: int = 0, percent_bp: int | None = None,
                product_id: str | None = None):
        self.expenses.append(NS(kind=kind, amount_minor=amount, percent_bp=percent_bp, product_id=product_id,
                                period_start=start, period_end=end))
        return self

    def build(self):
        from app.reports import ShopData, build_facts

        data = ShopData(self.shop, ALMATY, self.products, self.versions, self.presets, self.orders,
                        self.expenses, self.tax_rates)
        return data, build_facts(data)


def period(a: date = P_START, b: date = P_END):
    from app.periods import Period

    return Period(a, b)


def golden_shop() -> Shop:
    """G001–G008 (spec 6.6) как заказы магазина за 01–14.11.2026."""
    d = date(2026, 11, 3)
    s = Shop().rate("cat", 1000)
    for pid, cost in [("G001", 1000), ("G002", 2400), ("G003", 1000), ("G004", 1200), ("G006", 1200),
                      ("G007", 400)]:
        s.product(pid, cost=cost * T)
    s.product("G005")
    s.product("G008")
    s.cost("G008", 1000 * T, None)
    s.cost("G008", 1300 * T, date(2026, 11, 10))
    s.order("completed", at(d), at(d), [{"pid": "G001", "qty": 2, "price": 2000 * T, "delivery": 200 * T}])
    s.order("completed", at(d), at(d), [{"pid": "G002", "qty": 1, "price": 2000 * T, "delivery": 100 * T}])
    s.order("cancelled", at(d), None, [{"pid": "G003", "qty": 1, "price": 2000 * T, "delivery": 100 * T}])
    s.order("returned", at(d), at(d), [{"pid": "G004", "qty": 1, "price": 3000 * T, "delivery": 100 * T,
                                        "returns": [{"at": at(d + timedelta(days=2)), "refund": 3000 * T,
                                                     "comm": 300 * T, "deliv": 100 * T}]}])
    s.order("completed", at(d), at(d), [{"pid": "G005", "qty": 1, "price": 1500 * T, "delivery": 100 * T}])
    s.order("returned", at(d), at(d), [{"pid": "G006", "qty": 1, "price": 3000 * T, "delivery": 100 * T,
                                        "returns": [{"at": at(d + timedelta(days=2)), "refund": 3000 * T,
                                                     "comm": 300 * T, "reverse": 100 * T}]}])
    s.order("partial_return", at(d), at(d), [{"pid": "G007", "qty": 3, "price": 1000 * T, "delivery": 150 * T,
                                              "returns": [{"at": at(d + timedelta(days=2)), "refund": 1000 * T,
                                                           "comm": 100 * T}]}])
    s.order("completed", at(d), at(d), [{"pid": "G008", "qty": 1, "price": 2000 * T, "delivery": 100 * T}])
    d12 = date(2026, 11, 12)
    s.order("completed", at(d12), at(d12), [{"pid": "G008", "qty": 1, "price": 2000 * T, "delivery": 100 * T}])
    return s


# ------------------------------------------------------------------------------------------------------------------
# 1. Golden через конвейер отчётов (build_facts → metrics_for → profit_breakdown)
# ------------------------------------------------------------------------------------------------------------------

def test_golden_through_reports_pipeline():
    from app.reports import metrics_for

    data, facts = golden_shop().build()
    m = metrics_for(facts, data.orders, data.tz, period())
    assert (m.orders_sum, m.cancelled_sum, m.net_sales, m.net_complete, m.profit, m.coverage_bp, m.margin_bp) == (
        22_500 * T, 2_000 * T, 13_500 * T, 12_000 * T, 2_450 * T, 8_889, 2_042)


def test_profit_breakdown_ladder_adds_up():
    from app.reports import profit_breakdown

    s = golden_shop().tax(400)
    s.expense("ads", date(2026, 11, 1), date(2026, 11, 30), amount=3_000 * T)
    s.expense("other", date(2026, 11, 1), date(2026, 11, 14), percent_bp=500)
    data, facts = s.build()
    pb = profit_breakdown(data, facts, period())
    steps = {x["key"]: x["minor"] for x in pb["steps"]}
    assert steps["net_sales"] + steps["cost"] + steps["commission"] + steps["delivery"] + steps["tax"] \
        == steps["product_profit"]
    assert steps["product_profit"] + steps["ads"] + steps["other_expenses"] == steps["store_profit"]
    assert steps["ads"] == -ref_round(3_000 * T * 14 / 30 * 1)  # 14 из 30 дней: 1 400 ₸
    assert steps["other_expenses"] == -ref_bp(13_500 * T, 500)  # 5 % от чистых продаж периода (все строки)


# ------------------------------------------------------------------------------------------------------------------
# 2. Границы периода: полночь по Алматы против UTC
# ------------------------------------------------------------------------------------------------------------------

def test_almaty_is_utc_plus_5():
    assert ALMATY.utcoffset(datetime(2026, 11, 14, 12)) == timedelta(hours=5)


@pytest.mark.parametrize("utc_time,inside", [
    (datetime(2026, 11, 14, 18, 59, 59, tzinfo=timezone.utc), True),   # 23:59:59 14.11 в Алматы
    (datetime(2026, 11, 14, 19, 0, 0, tzinfo=timezone.utc), False),    # 00:00 15.11 в Алматы
    (datetime(2026, 10, 31, 19, 0, 0, tzinfo=timezone.utc), True),     # 00:00 01.11 в Алматы
    (datetime(2026, 10, 31, 18, 59, 59, tzinfo=timezone.utc), False),  # 23:59:59 31.10 в Алматы
])
def test_sale_attributed_to_local_day(utc_time, inside):
    from app.reports import metrics_for

    s = Shop().rate("cat", 1000).product("A", cost=500 * T)
    s.order("completed", utc_time, utc_time, [{"pid": "A", "qty": 1, "price": 1000 * T}])
    data, facts = s.build()
    m = metrics_for(facts, data.orders, data.tz, period())
    assert m.net_sales == (1000 * T if inside else 0)
    assert m.orders_count == (1 if inside else 0)


def test_cost_version_effective_at_local_midnight():
    """Версия «с 10.11» действует для продажи в 00:30 10.11 по Алматы (это 19:30 09.11 UTC)."""
    from app.reports import metrics_for

    s = Shop().rate("cat", 0).product("A")
    s.cost("A", 100 * T, None)
    s.cost("A", 300 * T, date(2026, 11, 10))
    t = datetime(2026, 11, 9, 19, 30, tzinfo=timezone.utc)
    s.order("completed", t, t, [{"pid": "A", "qty": 1, "price": 1000 * T}])
    data, facts = s.build()
    assert facts[0].landed == 300 * T
    assert metrics_for(facts, data.orders, data.tz, period()).profit == 700 * T


def test_tax_rate_effective_at_local_midnight():
    s = Shop().rate("cat", 0).product("A", cost=0).tax(None).tax(400, date(2026, 11, 10))
    t = datetime(2026, 11, 9, 19, 30, tzinfo=timezone.utc)
    s.order("completed", t, t, [{"pid": "A", "qty": 1, "price": 1000 * T}])
    _data, facts = s.build()
    assert facts[0].tax == 40 * T


def test_return_reduces_its_own_period_not_the_sale_period():
    from app.reports import metrics_for

    s = Shop().rate("cat", 1000).product("A", cost=1000 * T)
    s.order("returned", at(date(2026, 11, 13)), at(date(2026, 11, 13)),
            [{"pid": "A", "qty": 1, "price": 3000 * T, "returns": [
                {"at": at(date(2026, 11, 16)), "refund": 3000 * T, "comm": 300 * T}]}])
    data, facts = s.build()
    m1 = metrics_for(facts, data.orders, data.tz, period())
    m2 = metrics_for(facts, data.orders, data.tz, period(date(2026, 11, 15), date(2026, 11, 28)))
    assert (m1.net_sales, m1.profit) == (3000 * T, 1700 * T)
    assert (m2.net_sales, m2.profit) == (-3000 * T, -1700 * T)
    assert m2.coverage_bp == 0 and m2.margin_bp == 0  # отрицательные продажи — без деления


# ------------------------------------------------------------------------------------------------------------------
# 3. Отмены, частичные отмены, нулевое количество
# ------------------------------------------------------------------------------------------------------------------

def test_cancelled_after_shipping_is_not_a_sale():
    from app.reports import metrics_for

    s = Shop().rate("cat", 1000).product("A", cost=500 * T)
    d = at(date(2026, 11, 5))
    s.order("cancelled", d, None, [{"pid": "A", "qty": 2, "price": 1000 * T, "delivery": 580 * T}],
            in_delivery_at=d)
    data, facts = s.build()
    m = metrics_for(facts, data.orders, data.tz, period())
    assert (m.orders_sum, m.cancelled_sum, m.net_sales, m.profit, m.coverage_bp) == (2000 * T, 2000 * T, 0, 0, 0)


def test_zero_qty_line_in_report():
    from app.reports import metrics_for, product_detail, product_stats

    s = Shop().rate("cat", 1000).product("A", cost=500 * T)
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "A", "qty": 0, "price": 1000 * T}])
    data, facts = s.build()
    m = metrics_for(facts, data.orders, data.tz, period())
    assert (m.net_sales, m.profit) == (0, 0)
    assert product_stats(data, facts, period())["A"].profit == 0


@pytest.mark.xfail(strict=True, reason="QA-FIN-4: карточка товара падает (деление на ноль) на позиции с qty = 0")
def test_product_detail_zero_qty_does_not_crash():
    from app.reports import product_detail

    s = Shop().rate("cat", 1000).product("A", cost=500 * T)
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "A", "qty": 0, "price": 1000 * T}])
    data, facts = s.build()
    detail = product_detail(data, facts, data.products["A"], period(), at(P_END))
    assert detail["economics"] is None or detail["economics"]["avg_price_minor"] == 0


@pytest.mark.xfail(strict=True, reason="QA-FIN-4: карточка товара падает (деление на ноль), если все полные продажи "
                                       "товара в периоде — по цене 0 ₸ (подарок/бонус)")
def test_product_detail_zero_price_sales_do_not_crash():
    from app.reports import product_detail

    s = Shop().rate("cat", 1000).product("A", cost=500 * T)
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "A", "qty": 1, "price": 0}])
    data, facts = s.build()
    detail = product_detail(data, facts, data.products["A"], period(), at(P_END))
    assert detail["economics"]["profit_per_unit_minor"] == -500 * T


# ------------------------------------------------------------------------------------------------------------------
# 4. Неизвестные затраты и покрытие
# ------------------------------------------------------------------------------------------------------------------

def test_coverage_with_mixed_known_unknown_costs():
    from app.reports import metrics_for, products_list

    s = Shop().rate("cat", 1000).product("K", cost=600 * T).product("U")  # U — закупка не задана
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "K", "qty": 1, "price": 1000 * T},
                                {"pid": "U", "qty": 3, "price": 1000 * T}])
    data, facts = s.build()
    m = metrics_for(facts, data.orders, data.tz, period())
    assert m.net_sales == 4000 * T and m.net_complete == 1000 * T
    assert m.coverage_bp == 2_500
    assert m.profit == 300 * T  # неизвестная себестоимость не считается нулём
    assert m.margin_bp == 3_000  # 300 / 1 000, не 300 / 4 000
    rows = {r["sku"]: r for r in products_list(data, facts, period(), None, "profit_desc", None, 0, 50)["items"]}
    assert rows["U"]["profit_minor"] is None and "no_cost" in rows["U"]["badges"]


def test_unknown_commission_rate_makes_line_unknown():
    from app.reports import metrics_for

    s = Shop().product("A", cost=100 * T)  # ставки категории нет
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "A", "qty": 1, "price": 1000 * T}])
    data, facts = s.build()
    m = metrics_for(facts, data.orders, data.tz, period())
    assert m.coverage_bp == 0 and m.profit == 0 and facts[0].sale_profit is None


@pytest.mark.xfail(strict=True, reason="QA-FIN-7: список товаров показывает прибыль части продаж товара как полную: "
                                       "в строке нет признака неполных данных (complete=False теряется)")
def test_product_row_marks_partial_profit():
    from app.reports import products_list

    s = Shop().rate("cat", 1000).product("A")
    s.cost("A", 500 * T, date(2026, 11, 10))  # закупка известна только с 10.11
    s.order("completed", at(date(2026, 11, 5)), at(date(2026, 11, 5)), [{"pid": "A", "qty": 5, "price": 1000 * T}])
    s.order("completed", at(date(2026, 11, 12)), at(date(2026, 11, 12)), [{"pid": "A", "qty": 1, "price": 1000 * T}])
    data, facts = s.build()
    row = products_list(data, facts, period(), None, "profit_desc", None, 0, 50)["items"][0]
    # прибыль 400 ₸ посчитана по 1 из 6 проданных штук; строка должна это показывать
    assert row["profit_minor"] is None or row.get("data_complete") is False or "incomplete" in row["badges"]


def test_later_unknown_return_changes_closed_period():
    """Документирует поведение (см. «Требует решения владельца»): возврат с неизвестной суммой, пришедший позже,
    выбрасывает продажу прошлого периода из полного набора — прибыль и покрытие прошлого периода меняются."""
    from app.reports import metrics_for

    def build(with_return: bool):
        s = Shop().rate("cat", 1000).product("A", cost=500 * T)
        d = at(date(2026, 11, 5))
        rets = [{"at": at(date(2026, 11, 20)), "refund": None, "comm": None}] if with_return else []
        s.order("returned" if with_return else "completed", d, d,
                [{"pid": "A", "qty": 1, "price": 1000 * T, "returns": rets}])
        data, facts = s.build()
        return metrics_for(facts, data.orders, data.tz, period())

    before, after = build(False), build(True)
    assert (before.profit, before.coverage_bp) == (400 * T, 10_000)
    assert (after.profit, after.coverage_bp) == (0, 0)


# ------------------------------------------------------------------------------------------------------------------
# 5. Плательщик НДС
# ------------------------------------------------------------------------------------------------------------------

def test_vat_payer_sale_against_reference():
    s = Shop(vat_payer=True).rate("cat", 1250).product("A", cost=3000 * T).tax(300)
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "A", "qty": 2, "price": 5000 * T, "delivery": 580 * T}])
    _data, facts = s.build()
    f = facts[0]
    revenue = ref_net(10_000 * T)
    comm = ref_bp(10_000 * T, ref_net_rate(1250))
    deliv = ref_net(580 * T)
    tax = ref_bp(revenue, 300)
    assert (f.gross, f.commission, f.delivery, f.tax) == (revenue, comm, deliv, tax)
    assert f.sale_profit == revenue - 6000 * T - comm - deliv - tax


def test_vat_payer_full_return_without_kaspi_commission_nets_to_zero():
    """Возврат без суммы комиссии от Kaspi — комиссия к возврату по ставке продажи: итог 0."""
    from app.reports import metrics_for

    s = Shop(vat_payer=True).rate("cat", 1250).product("A", cost=3000 * T)
    d = at(date(2026, 11, 5))
    s.order("returned", d, d, [{"pid": "A", "qty": 1, "price": 8000 * T,
                                "returns": [{"at": d, "refund": 8000 * T, "comm": None}]}])
    data, facts = s.build()
    assert metrics_for(facts, data.orders, data.tz, period()).profit == 0


@pytest.mark.xfail(strict=True, reason="QA-FIN-1: плательщик НДС — возвращённая комиссия Kaspi делится на 1,16, а "
                                       "комиссия продажи берётся по табличной ставке без НДС; полный возврат даёт "
                                       "ложный убыток (−10,65 ₸ на 8 000 ₸ в рассрочку)")
def test_vat_payer_full_return_with_kaspi_commission_nets_to_zero():
    """Заказ в рассрочку (ставка позиции 13,0 % с НДС) у плательщика НДС, полный возврат на склад.
    Так возврат записывает kaspi._ensure_full_return: commission_returned = 13 % от суммы (с НДС)."""
    from app.reports import metrics_for

    s = Shop(vat_payer=True).product("A", cost=3000 * T)
    d = at(date(2026, 11, 5))
    gross = 8000 * T
    s.order("returned", d, d, [{"pid": "A", "qty": 1, "price": gross, "rate": 1300,
                                "returns": [{"at": d, "refund": gross, "comm": ref_bp(gross, 1300)}]}])
    data, facts = s.build()
    # эталон: продажа и возврат взаимно гасятся; комиссия без НДС = 13 % × 11,34/13,0
    assert ref_bp(ref_bp(gross, 1300), 10_000 * 1134 // 1300) - ref_bp(gross, 1134) in (-1, 0, 1)
    assert metrics_for(facts, data.orders, data.tz, period()).profit == 0


# ------------------------------------------------------------------------------------------------------------------
# 6. Налог: продажа и возврат, смена ставки
# ------------------------------------------------------------------------------------------------------------------

def test_tax_on_sale_and_return_same_rate():
    from app.reports import metrics_for

    s = Shop().rate("cat", 1000).product("A", cost=1200 * T).tax(400)
    d = at(date(2026, 11, 5))
    s.order("returned", d, d, [{"pid": "A", "qty": 1, "price": 3000 * T, "delivery": 100 * T,
                                "returns": [{"at": d, "refund": 3000 * T, "comm": 300 * T, "deliv": 100 * T}]}])
    data, facts = s.build()
    m = metrics_for(facts, data.orders, data.tz, period())
    assert (m.tax_c, m.tax_returned_c, m.profit) == (120 * T, 120 * T, 0)


def test_tax_rate_change_between_sale_and_return():
    """Документирует правило ТЗ 2.1, 7.1 (ставка на дату события): продажа 3 %, возврат после смены на 4 % —
    налог «возвращается» больше, чем был удержан (+30 ₸ прибыли из воздуха). См. «Требует решения владельца»."""
    from app.reports import metrics_for

    s = Shop().rate("cat", 1000).product("A", cost=1200 * T).tax(300).tax(400, date(2026, 11, 10))
    d1, d2 = at(date(2026, 11, 5)), at(date(2026, 11, 11))
    s.order("returned", d1, d1, [{"pid": "A", "qty": 1, "price": 3000 * T,
                                  "returns": [{"at": d2, "refund": 3000 * T, "comm": 300 * T}]}])
    data, facts = s.build()
    m = metrics_for(facts, data.orders, data.tz, period())
    assert (m.tax_c, m.tax_returned_c) == (90 * T, 120 * T)
    assert m.profit == 30 * T


# ------------------------------------------------------------------------------------------------------------------
# 7. Расходы магазина и реклама
# ------------------------------------------------------------------------------------------------------------------

def test_fixed_expense_prorated_by_days():
    from app.reports import expenses_in

    s = Shop().expense("other", date(2026, 11, 1), date(2026, 11, 30), amount=30_000 * T)
    assert expenses_in(s.expenses, period())["other"] == 14_000 * T


def test_one_off_expense_single_day():
    from app.reports import expenses_in

    s = Shop().expense("other", date(2026, 11, 7), date(2026, 11, 7), amount=12_345)
    assert expenses_in(s.expenses, period()) == {"ads": 0, "other": 12_345}
    assert expenses_in(s.expenses, period(date(2026, 11, 8), date(2026, 11, 30)))["other"] == 0


@pytest.mark.xfail(strict=True, reason="QA-FIN-3: расход за период, разбитый по дням, теряет/добавляет тиыны: "
                                       "остаток округления не уходит на последний день (spec 6.5)")
def test_expense_daily_split_is_additive():
    from app.reports import expenses_in

    s = Shop().expense("ads", date(2026, 11, 1), date(2026, 11, 3), amount=100)  # 1 ₸ на 3 дня
    days = [expenses_in(s.expenses, period(date(2026, 11, k), date(2026, 11, k)))["ads"] for k in (1, 2, 3)]
    assert sum(days) == 100, days  # spec 6.5: остаток округления — на последний день записи


def test_percent_of_turnover_expense_and_negative_sales():
    from app.reports import expenses_in, sales_for

    s = Shop().rate("cat", 1000).product("A", cost=100 * T)
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "A", "qty": 3, "price": 333 * T + 33}])
    s.expense("ads", date(2026, 11, 1), date(2026, 11, 30), percent_bp=250)
    data, facts = s.build()
    exp = expenses_in(data.expenses, period(), sales_for(data, facts))
    assert exp["ads"] == ref_bp(3 * (333 * T + 33), 250)
    # период только с возвратом (продажи < 0) — расход 0, не отрицательный
    s2 = Shop().rate("cat", 1000).product("A", cost=100 * T)
    s2.order("returned", at(date(2026, 10, 20)), at(date(2026, 10, 20)),
             [{"pid": "A", "qty": 1, "price": 1000 * T, "returns": [{"at": d, "refund": 1000 * T, "comm": 0}]}])
    s2.expense("ads", date(2026, 11, 1), date(2026, 11, 30), percent_bp=250)
    data2, facts2 = s2.build()
    assert expenses_in(data2.expenses, period(), sales_for(data2, facts2))["ads"] == 0


def test_untargeted_ads_allocated_fully_by_net_sales_share():
    from app.reports import ads_by_product, expenses_in, sales_for

    s = Shop().rate("cat", 1000).product("A", cost=100 * T).product("B", cost=100 * T).product("C", cost=100 * T)
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "A", "qty": 1, "price": 1000 * T}, {"pid": "B", "qty": 2, "price": 1000 * T},
                                {"pid": "C", "qty": 4, "price": 1000 * T}])
    s.expense("ads", date(2026, 11, 1), date(2026, 11, 14), amount=1000)  # 10 ₸ на 7 000 ₸ продаж
    s.expense("ads", date(2026, 11, 1), date(2026, 11, 14), amount=500 * T, product_id="A")
    data, facts = s.build()
    alloc = ads_by_product(data, facts, period())
    total = expenses_in(data.expenses, period(), sales_for(data, facts))["ads"]
    assert sum(alloc.values()) == total == 1000 + 500 * T
    assert alloc["A"] == 500 * T + 142 and alloc["B"] == 285 and alloc["C"] == 573  # 1000·1/7, 2/7, 4/7 + остаток


def test_product_profit_after_ads_matches_shop_profit():
    from app.reports import metrics_for, overview, product_stats

    s = golden_shop()
    s.expense("ads", date(2026, 11, 1), date(2026, 11, 14), amount=700 * T)
    data, facts = s.build()
    stats = product_stats(data, facts, period())
    m = metrics_for(facts, data.orders, data.tz, period())
    ov = overview(data, facts, period(), at(P_END, 20))
    assert ov["kpi"]["profit_minor"] == m.profit - 700 * T == 1_750 * T
    # Документирует: доля рекламы товара без себестоимости (G005) не вычитается ни из одной известной прибыли товара,
    # поэтому сумма прибылей товаров больше прибыли магазина ровно на эту долю (77,77 ₸).
    from app.reports import ads_by_product

    complete_sum = sum(x.profit for x in stats.values() if x.profit is not None)
    share_g005 = ads_by_product(data, facts, period())["G005"]
    assert share_g005 == 70_000 * 1500 // 13_500
    assert complete_sum - ov["kpi"]["profit_minor"] == share_g005


# ------------------------------------------------------------------------------------------------------------------
# 8. Себестоимость: версии, отмена, «ко всей истории»
# ------------------------------------------------------------------------------------------------------------------

def test_same_day_versions_latest_created_wins():
    s = Shop().rate("cat", 0).product("A")
    s.cost("A", 100 * T, date(2026, 11, 5), created=1)
    s.cost("A", 200 * T, date(2026, 11, 5), created=2)
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "A", "qty": 1, "price": 1000 * T}])
    _data, facts = s.build()
    assert facts[0].unit_cost == 200 * T


def test_product_detail_economics_packaging_split_sums_to_landed():
    from app.reports import product_detail

    s = Shop().rate("cat", 1250).product("A", cost=1001, packaging=333)
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "A", "qty": 3, "price": 999}])
    data, facts = s.build()
    econ = product_detail(data, facts, data.products["A"], period(), at(P_END))["economics"]
    assert econ["purchase_delivery_minor"] + econ["packaging_minor"] + econ["other_cost_minor"] \
        + (econ["marketing_minor"] - econ["ads_minor"]) == econ["landed_minor"] == 1001
    assert econ["commission_minor"] == ref_round(ref_bp(2997, 1250) / 3)


# ------------------------------------------------------------------------------------------------------------------
# 9. Подсказки «языком денег»: средняя цена и минимальная цена
# ------------------------------------------------------------------------------------------------------------------

@pytest.mark.xfail(strict=True, reason="QA-FIN-2: «Утечки маржи»/карточка товара: средняя цена = чистые продажи / "
                                       "продано шт., т.е. возвраты занижают цену (2 × 5 000 ₸, 1 возврат → 2 500 ₸)")
def test_price_guard_avg_price_ignores_returns():
    from app.insights import _price_guard
    from app.reports import ads_by_product, product_stats

    s = Shop().rate("cat", 1250).product("A", cost=2000 * T)
    d = at(date(2026, 11, 5))
    s.order("partial_return", d, d, [{"pid": "A", "qty": 2, "price": 5000 * T, "returns": [
        {"at": d, "refund": 5000 * T, "comm": 625 * T}]}])
    data, facts = s.build()
    p = period(date(2026, 11, 1), date(2026, 11, 30))
    st = product_stats(data, facts, p)["A"]
    row, _hint = _price_guard(data, facts, "A", st, p, ads_by_product(data, facts, p), False, None)
    assert row["avg_price_minor"] == 5000 * T


@pytest.mark.xfail(strict=True, reason="QA-FIN-8: ставка комиссии ≥ ~99,5 % (или комиссия + налог ≥ 100 %) — "
                                       "ValueError в min_price_no_loss роняет «Обзор → деньги» (500)")
def test_price_guard_survives_extreme_rates():
    from app.insights import _price_guard
    from app.reports import ads_by_product, product_stats

    s = Shop().rate("cat", 9_000).product("A", cost=100 * T).tax(1_500)
    d = at(date(2026, 11, 5))
    s.order("completed", d, d, [{"pid": "A", "qty": 1, "price": 1000 * T}])
    data, facts = s.build()
    p = period(date(2026, 11, 1), date(2026, 11, 30))
    st = product_stats(data, facts, p)["A"]
    row, _ = _price_guard(data, facts, "A", st, p, ads_by_product(data, facts, p), False, 1_500)
    assert row is not None and row["min_price_minor"] is None


# ------------------------------------------------------------------------------------------------------------------
# 10. Объяснение изменения прибыли (помощник)
# ------------------------------------------------------------------------------------------------------------------

def _two_periods_shop(tax: bool) -> Shop:
    s = Shop().rate("cat", 1000).product("A", cost=500 * T)
    if tax:
        s.tax(1000)
    s.order("completed", at(date(2026, 11, 3)), at(date(2026, 11, 3)), [{"pid": "A", "qty": 2, "price": 1000 * T}])
    s.order("completed", at(date(2026, 11, 20)), at(date(2026, 11, 20)), [{"pid": "A", "qty": 3, "price": 1500 * T}])
    return s


@pytest.mark.parametrize("tax", [False, True])
def test_explain_profit_change_effects_sum_to_change(tax):
    from app.reports import explain_profit_change

    data, facts = _two_periods_shop(tax).build()
    out = explain_profit_change(data, facts, period(), period(date(2026, 11, 15), date(2026, 11, 28)))
    assert sum(out["effects"].values()) == out["change_minor"]


@pytest.mark.xfail(strict=True, reason="QA-FIN-11: explain_profit_change — в строке товара unit_minor без налога: "
                                       "volume + unit + returns ≠ effect при заданной ставке налога")
def test_explain_profit_change_product_row_includes_tax():
    from app.reports import explain_profit_change

    data, facts = _two_periods_shop(True).build()
    out = explain_profit_change(data, facts, period(), period(date(2026, 11, 15), date(2026, 11, 28)))
    row = out["products"][0]
    assert abs(row["volume_minor"] + row["unit_minor"] + row["returns_minor"] - row["effect_minor"]) <= 1, row
