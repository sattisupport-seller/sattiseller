"""QA-FIN (независимый аудит, 10.12.2026): эталонный калькулятор и сверка с finance / money / kaspi_tariffs.

Эталон написан заново на Fraction и НЕ импортирует расчётные функции приложения (money, finance, kaspi_tariffs
используются только как «тестируемое»). Ожидаемые числа golden-набора — из docs/spec.md 6.6 и docs/spec-2.1.md 7.4.
Тесты, которые показывают настоящую ошибку, помечены xfail(strict=True, reason="QA-FIN-<n>: ...").
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from fractions import Fraction

import pytest

# ------------------------------------------------------------------------------------------------------------------
# Эталон (свой код)
# ------------------------------------------------------------------------------------------------------------------

T = 100  # тиынов в тенге
NBSP = "\u00a0"  # приложение разделяет разряды и «₸» неразрывным пробелом
VAT = Fraction(116, 100)
# Пары ставок Kaspi «с НДС → без НДС» (тарифы с 05.01.2026, данные владельца по акции 0-0-24)
KASPI_NET = {730: 640, 1250: 1090, 1550: 1350, 770: 675, 1300: 1134, 1610: 1402}


def ref_round(x: Fraction | int) -> int:
    """Половина — от нуля (ROUND_HALF_UP в смысле Excel)."""
    x = Fraction(x)
    sign = -1 if x < 0 else 1
    a = abs(x)
    whole, rest = divmod(a.numerator, a.denominator)
    if 2 * rest >= a.denominator:
        whole += 1
    return sign * whole


def ref_bp(amount: int, bp: int) -> int:
    return ref_round(Fraction(amount * bp, 10_000))


def ref_net(amount_with_vat: int) -> int:
    return ref_round(Fraction(amount_with_vat) / VAT)


def ref_net_rate(bp: int) -> int:
    if bp in KASPI_NET:
        return KASPI_NET[bp]
    return ref_round(Fraction(bp * 1090, 1250))


@dataclass
class RRet:
    qty: int
    refund: int | None
    comm_back: int | None
    deliv_back: int | None
    reverse: int | None
    sellable: bool | None
    tax_bp: int | None = None  # ставка налога на дату возврата


@dataclass
class RLine:
    qty: int
    price: int  # цена единицы, тиыны (с НДС, как платит покупатель)
    cost: int | None  # себестоимость единицы
    delivery: int | None  # доставка за строку (с НДС)
    rate: int | None  # ставка комиссии с НДС, bp
    status: str = "completed"
    tax_bp: int | None = None
    vat: bool = False
    returns: list[RRet] = field(default_factory=list)


def ref_sale(line: RLine) -> dict:
    total = line.price * line.qty
    if line.vat:
        revenue = ref_net(total)
        commission = None if line.rate is None else ref_bp(total, ref_net_rate(line.rate))
        delivery = None if line.delivery is None else ref_net(line.delivery)
    else:
        revenue = total
        commission = None if line.rate is None else ref_bp(total, line.rate)
        delivery = line.delivery
    landed = None if line.cost is None else line.cost * line.qty
    tax = 0 if line.tax_bp is None else ref_bp(revenue, line.tax_bp)
    profit = None
    if landed is not None and commission is not None and delivery is not None:
        profit = revenue - landed - commission - delivery - tax
    return {"revenue": revenue, "commission": commission, "delivery": delivery, "landed": landed, "tax": tax,
            "profit": profit}


def ref_return_delta(line: RLine, r: RRet) -> int | None:
    if None in (r.refund, r.comm_back, r.deliv_back, r.reverse, r.sellable):
        return None
    if r.sellable and line.cost is None:
        return None
    recovered = line.cost * r.qty if r.sellable else 0
    tax_back = 0 if r.tax_bp is None else ref_bp(r.refund, r.tax_bp)
    return -r.refund + recovered + r.comm_back + tax_back - (r.reverse - r.deliv_back)


def ref_line_total(line: RLine) -> tuple[int, int | None]:
    """(чистые продажи, прибыль или None)."""
    if line.status == "cancelled":
        return 0, 0
    if line.status != "completed":
        return 0, None
    s = ref_sale(line)
    net = s["revenue"]
    profit = s["profit"]
    ok = profit is not None
    for r in line.returns:
        d = ref_return_delta(line, r)
        if None in (r.refund, r.comm_back, r.deliv_back, r.reverse, r.sellable):
            ok = False
        else:
            net -= r.refund
        if d is None:
            ok = False
        elif profit is not None:
            profit += d
    return net, (profit if ok else None)


def ref_totals(lines: list[RLine]) -> dict:
    orders = gross = cancelled = returns = net_all = net_c = profit = 0
    for ln in lines:
        s = ln.price * ln.qty
        orders += s
        if ln.status == "cancelled":
            cancelled += s
            continue
        if ln.status != "completed":
            continue
        gross += s
        returns += sum(r.refund or 0 for r in ln.returns)
        net, p = ref_line_total(ln)
        net_all += net
        if p is not None:
            net_c += net
            profit += p
    return {"orders": orders, "gross": gross, "returns": returns, "cancelled": cancelled, "net_all": net_all,
            "net_c": net_c, "profit": profit,
            "coverage": ref_round(Fraction(net_c * 10_000, net_all)) if net_all else 0,
            "margin": ref_round(Fraction(profit * 10_000, net_c)) if net_c else 0}


def ref_format(minor: int) -> str:
    t = ref_round(Fraction(minor, 100))
    s = f"{abs(t):,}".replace(",", NBSP)
    return ("−" if t < 0 else "") + s + NBSP + "₸"


# --- Kaspi доставка (гид q2288, тенге без НДС) — свой табличный эталон
def ref_tariff(order_sum_tenge: int, zone: str = "city") -> int:
    if order_sum_tenge < 1000:
        return 49
    if order_sum_tenge < 3000:
        return 149
    if order_sum_tenge < 5000:
        return 199
    if order_sum_tenge < 10_000:
        return 699 if zone == "city" else 799
    return {"city": 1099, "kz": 1299, "express": 1699}[zone]  # вес ≤ 5 кг / не задан


def ref_unit_profit(price: int, cost: int, rate: int, vat: bool = False, tax_bp: int | None = None,
                    tariff_minor: int | None = None) -> int:
    tariff = tariff_minor if tariff_minor is not None else ref_tariff(price // 100) * 100
    if vat:
        revenue = ref_net(price)
        comm = ref_bp(price, ref_net_rate(rate))
        deliv = tariff
    else:
        revenue = price
        comm = ref_bp(price, rate)
        deliv = tariff + ref_bp(tariff, 1600)
    tax = 0 if tax_bp is None else ref_bp(revenue, tax_bp)
    return revenue - comm - deliv - cost - tax


# ------------------------------------------------------------------------------------------------------------------
# Адаптер к приложению
# ------------------------------------------------------------------------------------------------------------------

def to_app(line: RLine):
    from app.finance import Return, SaleLine

    rets = []
    for r in line.returns:
        tax_back = 0 if (r.tax_bp is None or r.refund is None) else ref_bp(r.refund, r.tax_bp)
        rets.append(Return(returned_qty=r.qty, refund_minor=r.refund, commission_returned_minor=r.comm_back,
                           delivery_returned_minor=r.deliv_back, reverse_delivery_minor=r.reverse,
                           goods_sellable=r.sellable, tax_returned_minor=tax_back))
    return SaleLine(qty=line.qty, unit_price_minor=line.price, status=line.status, unit_cost_minor=line.cost,
                    buyer_delivery_minor=line.delivery, commission_rate_bp=line.rate, returns=rets,
                    tax_rate_bp=line.tax_bp, vat_payer=line.vat)


# ------------------------------------------------------------------------------------------------------------------
# 1. Golden G001–G008 + агрегат; R001–R004; G009–G010 — эталон и приложение против чисел из ТЗ
# ------------------------------------------------------------------------------------------------------------------

def golden() -> dict[str, RLine]:
    full = dict(sellable=True)
    return {
        "G001": RLine(2, 2000 * T, 1000 * T, 200 * T, 1000),
        "G002": RLine(1, 2000 * T, 2400 * T, 100 * T, 1000),
        "G003": RLine(1, 2000 * T, 1000 * T, 100 * T, 1000, status="cancelled"),
        "G004": RLine(1, 3000 * T, 1200 * T, 100 * T, 1000,
                      returns=[RRet(1, 3000 * T, 300 * T, 100 * T, 0, **full)]),
        "G005": RLine(1, 1500 * T, None, 100 * T, 1000),
        "G006": RLine(1, 3000 * T, 1200 * T, 100 * T, 1000,
                      returns=[RRet(1, 3000 * T, 300 * T, 0, 100 * T, **full)]),
        "G007": RLine(3, 1000 * T, 400 * T, 150 * T, 1000,
                      returns=[RRet(1, 1000 * T, 100 * T, 0, 0, **full)]),
        "G008a": RLine(1, 2000 * T, 1000 * T, 100 * T, 1000),
        "G008b": RLine(1, 2000 * T, 1300 * T, 100 * T, 1000),
    }


GOLDEN_PROFIT_TENGE = {"G001": 1400, "G002": -700, "G003": 0, "G004": 0, "G005": None, "G006": -200,
                       "G007": 850, "G008a": 700, "G008b": 400}


@pytest.mark.parametrize("key", list(GOLDEN_PROFIT_TENGE))
def test_golden_line_reference_and_app_match_spec(key):
    from app.finance import calc_line

    line = golden()[key]
    exp = GOLDEN_PROFIT_TENGE[key]
    exp_minor = None if exp is None else exp * T
    _net, ref_profit = ref_line_total(line)
    assert ref_profit == exp_minor, f"эталон {key}: {ref_profit}"
    app = calc_line(to_app(line))
    assert app.profit_minor == exp_minor, f"приложение {key}: {app.profit_minor}"


def test_golden_aggregate_matches_spec():
    from app.finance import calc_totals

    lines = list(golden().values())
    ref = ref_totals(lines)
    app = calc_totals([to_app(x) for x in lines])
    spec = {"orders": 22_500 * T, "gross": 20_500 * T, "returns": 7_000 * T, "cancelled": 2_000 * T,
            "net_all": 13_500 * T, "net_c": 12_000 * T, "profit": 2_450 * T, "coverage": 8_889, "margin": 2_042}
    assert ref == spec
    assert (app.orders_minor, app.completed_gross_minor, app.returns_minor, app.cancelled_minor,
            app.net_sales_all_minor, app.net_sales_complete_minor, app.profit_minor, app.coverage_bp,
            app.margin_bp) == tuple(spec.values())


def test_rounding_r001_r004():
    from app.finance import sale_result
    from app.money import format_tenge

    r001 = RLine(1, 999 * T, 500 * T, 0, 750)
    assert ref_sale(r001)["commission"] == 7_493 and ref_sale(r001)["profit"] == 42_407
    app = sale_result(to_app(r001))
    assert (app.commission_minor, app.profit_minor) == (7_493, 42_407)
    assert format_tenge(42_407) == ref_format(42_407) == "424\u00a0₸"
    assert format_tenge(42_450) == ref_format(42_450) == "425\u00a0₸"  # R002
    assert format_tenge(-42_450) == ref_format(-42_450) == "−425\u00a0₸"  # R003
    r004 = RLine(1, 333 * T, 0, 0, 0, tax_bp=150)  # R004: 499,5 тиына → 500
    assert ref_sale(r004)["tax"] == 500 == sale_result(to_app(r004)).tax_minor


def test_golden_tax_g009_g010():
    from app.finance import calc_line

    g009 = RLine(1, 10_000 * T, 6_000 * T, 0, 1000, tax_bp=400)
    g010 = RLine(1, 3000 * T, 1200 * T, 100 * T, 1000, tax_bp=400,
                 returns=[RRet(1, 3000 * T, 300 * T, 100 * T, 0, True, tax_bp=400)])
    assert ref_line_total(g009)[1] == 2_600 * T == calc_line(to_app(g009)).profit_minor
    assert ref_line_total(g010)[1] == 0 == calc_line(to_app(g010)).profit_minor


# ------------------------------------------------------------------------------------------------------------------
# 2. Случайная сверка (свойства): обычный продавец и плательщик НДС
# ------------------------------------------------------------------------------------------------------------------

def _rand_line(rng: random.Random, vat: bool) -> RLine:
    qty = rng.choice([0, 1, 1, 2, 3, 7, 1000])
    price = rng.choice([0, 1, 50, 99, 333 * T, 999 * T, rng.randint(1, 5_000_000), 10 ** 13 + 50])
    cost = rng.choice([None, 0, 1, rng.randint(0, 3_000_000)])
    delivery = rng.choice([None, 0, 58_000, rng.randint(0, 200_000)])
    rate = rng.choice([None, 0, 730, 750, 1000, 1250, 1300, 1550, 1610, 333, rng.randint(1, 3000)])
    tax_bp = rng.choice([None, 0, 150, 300, 400, 1200])
    status = rng.choice(["completed"] * 6 + ["cancelled", "pending", "in_progress"])
    rets = []
    if qty and rng.random() < 0.4:
        rq = rng.randint(1, qty)
        refund = price * rq
        rets.append(RRet(rq, rng.choice([refund, None]), rng.choice([ref_bp(refund, rate or 0), 0, None]),
                         rng.choice([0, 100 * T, None]), rng.choice([0, 100 * T, None]),
                         rng.choice([True, False, None]), tax_bp))
    return RLine(qty, price, cost, delivery, rate, status, tax_bp, vat, rets)


@pytest.mark.parametrize("vat", [False, True])
def test_random_lines_match_reference(vat):
    from app.finance import calc_line, sale_result

    rng = random.Random(20261210 + vat)
    for _ in range(3000):
        line = _rand_line(rng, vat)
        ref = ref_sale(line)
        app = sale_result(to_app(line))
        assert (app.gross_minor, app.commission_minor, app.delivery_minor, app.landed_minor, app.tax_minor,
                app.profit_minor) == (ref["revenue"], ref["commission"], ref["delivery"], ref["landed"],
                                      ref["tax"], ref["profit"]), line
        net, profit = ref_line_total(line)
        res = calc_line(to_app(line))
        assert res.profit_minor == profit, line
        if line.status == "completed":
            assert res.net_sales_minor == net, line
        assert res.is_complete == (profit is not None), line


def test_random_totals_match_reference():
    from app.finance import calc_totals

    rng = random.Random(7)
    for _ in range(300):
        lines = [_rand_line(rng, False) for _ in range(rng.randint(1, 12))]
        ref = ref_totals(lines)
        app = calc_totals([to_app(x) for x in lines])
        assert (app.orders_minor, app.cancelled_minor, app.net_sales_all_minor, app.net_sales_complete_minor,
                app.profit_minor, app.coverage_bp, app.margin_bp) == (
            ref["orders"], ref["cancelled"], ref["net_all"], ref["net_c"], ref["profit"], ref["coverage"],
            ref["margin"]), lines


def test_margin_uses_same_set_mixed_known_unknown():
    """Маржа = прибыль полного набора / продажи полного набора (не все продажи) — 6.5."""
    from app.finance import calc_totals

    known = RLine(1, 10_000 * T, 5_000 * T, 0, 1000)  # прибыль 4 000
    unknown = RLine(1, 10_000 * T, None, 0, 1000)
    app = calc_totals([to_app(known), to_app(unknown)])
    assert app.coverage_bp == 5_000
    assert app.margin_bp == 4_000  # 4 000 / 10 000, не 4 000 / 20 000


def test_one_tiyn_half_up_cases():
    from app.money import apply_bp, round_half_up_div

    # 0,5 тиына: от нуля в обе стороны
    assert apply_bp(5, 1000) == ref_bp(5, 1000) == 1  # 0,5 → 1
    assert apply_bp(15, 1000) == 2  # 1,5 → 2 (не банковское 2/… 2,5 → 3 ниже)
    assert apply_bp(25, 1000) == 3  # 2,5 → 3 (банковское дало бы 2)
    assert round_half_up_div(-5, 10) == ref_round(Fraction(-5, 10)) == -1
    assert round_half_up_div(5, -10) == -1
    assert round_half_up_div(-25, 10) == -3


def test_huge_amounts_exact_and_formatted():
    from app.finance import calc_totals
    from app.money import apply_bp, format_tenge

    big = 9_000_000_000_000_000  # ≈ предел BigInteger 9,2e18 тиынов
    assert apply_bp(big, 1250) == ref_bp(big, 1250) == 1_125_000_000_000_000
    assert format_tenge(big) == ref_format(big) == "90\u00a0000\u00a0000\u00a0000\u00a0000\u00a0₸"
    lines = [RLine(1000, 10 ** 13, 10 ** 12, 0, 1250) for _ in range(5)]
    assert calc_totals([to_app(x) for x in lines]).profit_minor == ref_totals(lines)["profit"]


def test_zero_qty_line_is_harmless():
    from app.finance import calc_totals

    z = RLine(0, 5000 * T, 1000 * T, 0, 1000)
    app = calc_totals([to_app(z)])
    assert (app.net_sales_all_minor, app.profit_minor, app.coverage_bp, app.margin_bp) == (0, 0, 0, 0)


def test_negative_profit_and_margin():
    from app.finance import calc_totals

    loss = RLine(1, 1000 * T, 2000 * T, 100 * T, 1000)
    app = calc_totals([to_app(loss)])
    ref = ref_totals([loss])
    assert app.profit_minor == ref["profit"] == -1200 * T
    assert app.margin_bp == ref["margin"] == -12_000


@pytest.mark.xfail(strict=True, reason="QA-FIN-9: format_tenge(-49) показывает «−0 ₸» (минус у нуля)")
def test_format_small_negative_is_zero_without_minus():
    from app.money import format_tenge

    assert format_tenge(-49) == ref_format(-49) == "0\u00a0₸"


# ------------------------------------------------------------------------------------------------------------------
# 3. Разбор сумм
# ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("raw,minor", [("0", 0), ("1", 100), ("1.5", 150), ("0.01", 1), ("1e3", 100_000),
                                       ("-2", -200), (12, 1200)])
def test_parse_tenge_ok(raw, minor):
    from app.money import parse_tenge_to_minor

    assert parse_tenge_to_minor(raw) == minor


@pytest.mark.parametrize("raw", ["0.001", "abc", "NaN", "1,5"])
def test_parse_tenge_rejects(raw):
    from app.money import parse_tenge_to_minor

    with pytest.raises(ValueError):
        parse_tenge_to_minor(raw)


@pytest.mark.xfail(strict=True, reason="QA-FIN-6: parse_tenge_to_minor('Infinity'/'sNaN') — не ValueError "
                                       "(OverflowError/InvalidOperation) → 500 вместо 422")
@pytest.mark.parametrize("raw", ["Infinity", "-Infinity", "sNaN"])
def test_parse_tenge_rejects_special_values(raw):
    from app.money import parse_tenge_to_minor

    with pytest.raises(ValueError):
        parse_tenge_to_minor(raw)


@pytest.mark.xfail(strict=True, reason="QA-FIN-6: импорт затрат: ячейка 'NaN'/'Infinity' роняет разбор исключением")
@pytest.mark.parametrize("raw", ["NaN", "Infinity", "inf"])
def test_import_cell_special_values_are_row_errors(raw):
    from app.imports import parse_money_cell

    value, err = parse_money_cell(raw, required=True)
    assert value is None and err


@pytest.mark.xfail(strict=True, reason="QA-FIN-5: Kaspi basePrice/deliveryCostForSeller разбираются через float и "
                                       "round() (банковское округление, тиыны теряются)")
def test_kaspi_fractional_amounts_half_up():
    from app.kaspi_client import parse_entry, parse_order

    e = parse_entry({"id": "1", "attributes": {"quantity": 1, "basePrice": 2000.5}})
    assert e.unit_price == 2001  # половина — вверх (ROUND_HALF_UP); round(2000.5) = 2000
    o = parse_order({"id": "1", "attributes": {"creationDate": 0, "deliveryCostForSeller": 2.5}})
    assert o.seller_delivery == 3


@pytest.mark.xfail(strict=True, reason="QA-FIN-10: kaspi_pay.money_minor округляет до тиына банковским правилом")
def test_kaspi_pay_money_half_up():
    from app.kaspi_pay import money_minor

    assert money_minor("0,125") == 13
    assert money_minor("0,025") == 3


# ------------------------------------------------------------------------------------------------------------------
# 4. Прогноз Kaspi (kaspi_tariffs): тарифы, НДС, прибыль единицы, минимальная цена
# ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("tenge", [0, 999, 1000, 2999, 3000, 4999, 5000, 9999, 10_000, 250_000])
@pytest.mark.parametrize("zone", ["city", "kz"])
def test_delivery_tariff_boundaries(tenge, zone):
    from app.kaspi_tariffs import delivery_tariff_tenge

    assert delivery_tariff_tenge(tenge, zone) == ref_tariff(tenge, zone)


def test_vat_helpers_against_reference():
    from app.kaspi_tariffs import net_rate_bp, with_vat, without_vat

    for x in [0, 1, 2, 3, 58, 116, 999, 58_000, 1_000_001, 10 ** 15 + 7]:
        assert without_vat(x) == ref_net(x)
        assert with_vat(x) == x + ref_bp(x, 1600)
    for bp in [730, 1250, 1550, 770, 1300, 1610, 1000, 333]:
        assert net_rate_bp(bp) == ref_net_rate(bp)


def test_unit_profit_random_against_reference():
    from app.kaspi_tariffs import unit_profit

    rng = random.Random(42)
    for _ in range(3000):
        price = rng.randint(0, 3_000_000) * rng.choice([1, 100])
        cost = rng.randint(0, 2_000_000)
        rate = rng.choice([730, 1250, 1550, 1300, 1000, 333])
        vat = rng.random() < 0.5
        tax = rng.choice([None, 300, 400])
        app = unit_profit(price, cost, rate, vat_payer=vat, tax_bp=tax)
        assert app.profit_minor == ref_unit_profit(price, cost, rate, vat, tax), (price, cost, rate, vat, tax)


@pytest.mark.parametrize("vat", [False, True])
def test_min_price_no_loss_is_true_minimum(vat):
    """Минимальная цена = первая целая цена в тенге, где прибыль ≥ 0 (перебор по эталону)."""
    from app.kaspi_tariffs import min_price_no_loss

    for cost_t in [0, 100, 500, 900, 2000, 4300, 7000]:
        for rate in [730, 1300, 1610]:
            for tax in [None, 400]:
                cost = cost_t * T
                expected = next(p for p in range(1, 60_000)
                                if ref_unit_profit(p * T, cost, rate, vat, tax) >= 0)
                got = min_price_no_loss(cost, rate, vat_payer=vat, tax_bp=tax)
                assert got == expected * T, (cost_t, rate, tax, vat, got, expected)


def test_min_price_impossible_rate_raises_value_error():
    from app.kaspi_tariffs import min_price_no_loss

    with pytest.raises(ValueError):
        min_price_no_loss(1000, 9_000, tax_bp=1_500)
