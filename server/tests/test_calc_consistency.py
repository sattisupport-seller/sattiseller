"""ЭТАП 2 (CALC_MAP.md): одни и те же данные — одинаковые цифры везде.

Факт (finance.sale_result → «Обзор», «Товары», экономика товара, отчёты, Excel) и прогноз
(kaspi_tariffs.unit_profit → «Утечки маржи», минимальная цена, подсказка о пороге доставки) для одной
продажи одной единицы должны давать одну и ту же прибыль. Формулы здесь не меняются — только проверяются.
"""

from __future__ import annotations

import pytest

from app.finance import Return, SaleLine, calc_line, calc_totals, sale_result
from app.kaspi_tariffs import (TIERS, min_price_no_loss, threshold_hint, unit_profit, with_vat, without_vat)

TARIFF = 94_100  # тариф доставки без НДС, тиыны (941 ₸)


def fact(price: int, cost: int, rate_bp: int, *, vat: bool, tax_bp: int | None, delivery_with_vat: int) -> int | None:
    line = SaleLine(qty=1, unit_price_minor=price, status="completed", unit_cost_minor=cost,
                    buyer_delivery_minor=delivery_with_vat, commission_rate_bp=rate_bp, tax_rate_bp=tax_bp,
                    vat_payer=vat)
    return sale_result(line).profit_minor


def forecast(price: int, cost: int, rate_bp: int, *, vat: bool, tax_bp: int | None) -> int:
    return unit_profit(price, cost, rate_bp, vat_payer=vat, tax_bp=tax_bp, delivery_tariff_minor=TARIFF).profit_minor


CASES = [
    # (название, цена, себестоимость)
    ("обычный товар", 1_000_000, 540_000),
    ("нулевая цена", 0, 150_000),
    ("очень большие суммы", 999_999_999_900, 500_000_000_000),
    ("скидка (цена после скидки)", 900_000, 540_000),
]


@pytest.mark.parametrize("vat", [False, True], ids=["НДС выкл", "НДС вкл"])
@pytest.mark.parametrize("tier", list(TIERS), ids=list(TIERS))
@pytest.mark.parametrize("name,price,cost", CASES, ids=[c[0] for c in CASES])
def test_fact_equals_forecast(name: str, price: int, cost: int, tier: str, vat: bool) -> None:
    rate = TIERS[tier].rate_bp
    for tax_bp in (None, 300):
        f = fact(price, cost, rate, vat=vat, tax_bp=tax_bp, delivery_with_vat=with_vat(TARIFF))
        p = forecast(price, cost, rate, vat=vat, tax_bp=tax_bp)
        if vat:
            # Плательщик НДС: факт хранит доставку с НДС и снимает НДС (÷1,16), прогноз берёт тариф без НДС.
            # without_vat(with_vat(x)) может отличаться от x на 1 тиын округления — см. DECISIONS.md, D-11.
            assert abs(f - p) <= 1, (name, tier, tax_bp, f, p)
        else:
            assert f == p, (name, tier, tax_bp, f, p)


def test_vat_roundtrip_drift_is_at_most_one_tiyn() -> None:
    worst = max(abs(without_vat(with_vat(x)) - x) for x in range(0, 300_000, 7))
    assert worst <= 1


def test_commission_categories_order() -> None:
    """Чем выше ставка категории, тем меньше прибыль — при одинаковой цене и себестоимости."""
    profits = [fact(1_000_000, 540_000, TIERS[k].rate_bp, vat=False, tax_bp=None, delivery_with_vat=0)
               for k in ("low", "main", "high")]
    assert profits[0] > profits[1] > profits[2]
    assert profits[1] == 1_000_000 - 540_000 - 125_000


def test_return_changes_profit_and_net_sales() -> None:
    """Возврат годного товара: −возврат + себестоимость + комиссия обратно − (обратная доставка − возвращённая)."""
    ret = Return(returned_qty=1, refund_minor=1_000_000, commission_returned_minor=125_000,
                 delivery_returned_minor=0, reverse_delivery_minor=50_000, goods_sellable=True)
    line = SaleLine(qty=1, unit_price_minor=1_000_000, status="completed", unit_cost_minor=540_000,
                    buyer_delivery_minor=109_156, commission_rate_bp=1250, returns=[ret])
    res = calc_line(line)
    sale = 1_000_000 - 540_000 - 125_000 - 109_156
    assert res.net_sales_minor == 0
    assert res.profit_minor == sale - 1_000_000 + 540_000 + 125_000 - 50_000
    totals = calc_totals([line])
    assert totals.profit_minor == res.profit_minor


def test_zero_price_totals_have_no_division_by_zero() -> None:
    line = SaleLine(qty=1, unit_price_minor=0, status="completed", unit_cost_minor=0, buyer_delivery_minor=0,
                    commission_rate_bp=1250)
    t = calc_totals([line])
    assert t.margin_bp == 0 and t.coverage_bp == 0 and t.profit_minor == 0


@pytest.mark.parametrize("vat", [False, True], ids=["НДС выкл", "НДС вкл"])
def test_min_price_no_loss_is_break_even(vat: bool) -> None:
    """Минимальная цена без убытка: при ней прибыль ≥ 0, на 1 ₸ дешевле (в том же диапазоне тарифа) — < 0."""
    cost, rate = 540_000, TIERS["main"].rate_bp
    p = min_price_no_loss(cost, rate, vat_payer=vat, tax_bp=300)
    assert unit_profit(p, cost, rate, vat_payer=vat, tax_bp=300).profit_minor >= 0
    assert unit_profit(p - 100, cost, rate, vat_payer=vat, tax_bp=300).profit_minor < 0


def test_threshold_hint_only_when_cheaper_price_earns_more() -> None:
    hint = threshold_hint(1_000_000, 540_000, TIERS["main"].rate_bp)
    if hint is not None:
        assert hint.gain_minor > 0
