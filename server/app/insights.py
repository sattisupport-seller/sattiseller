"""Главный экран «языком денег» (К-33, А5). Вся арифметика — здесь и в kaspi_tariffs/finance; приложение показывает.

- Утечки маржи: товары в минусе или около нуля за 30 дней (после комиссии с НДС, рассрочки и доставки) —
  убыточные сверху, с разбивкой на единицу и итогом «за месяц вы теряете N ₸ на M товарах».
- Минимальная цена без убытка — по худшей ставке (акция 0-0-24: повышенную комиссию нельзя переложить на
  покупателя, правило Kaspi 3.5), с доставкой по порогам Kaspi и налогом.
- Подсказка «цена чуть выше порога доставки».
- Защита от отмен: товары, которые сейчас сняты с продажи (или сняли бы — в режиме презентации), и доля отмен
  против порога Kaspi 3 %. Слово «штраф» не используем: денежного штрафа в правилах Kaspi нет.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session as DbSession

from .kaspi_tariffs import (DEFAULT_TIER, min_price_no_loss, promo_rate_bp, threshold_hint, unit_profit,
                            without_vat)
from .money import round_half_up_div
from .periods import resolve
from .reports import (SALE_STATUSES, ItemFact, ShopData, ads_by_product, local_day, product_stats, rate_on,
                      tax_rate_bp_on, unit_cost_on)

LEAK_MARGIN_BP = 300  # «около нуля»: маржа не больше 3 %
CANCEL_LIMIT_BP = 300  # порог Kaspi: отмены по вине продавца — меньше 3 %
# К-37 (30.11, реальный магазин): Kaspi отдаёт причину отмены (cancellationReason). По вине продавца — «нет в наличии»
# (MERCHANT_OUT_OF_STOCK, PRODUCT_OUT_OF_STOCK) и любые MERCHANT_…; покупатель, банк (RFO_REJECTED), «не забрал»,
# технический сбой — не по вине продавца. Допущение: сверить с показателем отмен в кабинете Kaspi.
SELLER_CANCEL_REASONS = frozenset({"MERCHANT_OUT_OF_STOCK", "PRODUCT_OUT_OF_STOCK"})


def is_seller_cancel(reason: str | None) -> bool:
    return bool(reason) and (reason in SELLER_CANCEL_REASONS or reason.startswith("MERCHANT_"))
MAX_LEAKS = 20
MAX_HINTS = 10


def _rate_for(data: ShopData, category: str, day) -> int:
    preset = rate_on(data.presets.get(category, []), day)
    return preset.rate_bp if preset else DEFAULT_TIER.rate_bp


def _period_sales(facts: list[ItemFact], period, pid: str | None = None) -> dict[str, list[ItemFact]]:
    """QA-PERF-2: продажи периода, сгруппированные по товару, — один проход по фактам вместо прохода на каждый товар."""
    out: dict[str, list[ItemFact]] = {}
    for f in facts:
        if ((pid is None or f.product_id == pid) and f.is_sale and f.sale_day is not None
                and period.start <= f.sale_day <= period.end):
            out.setdefault(f.product_id, []).append(f)
    return out


def _per_unit(sales: list[ItemFact]) -> dict[str, int]:
    qty = commission = delivery = 0
    for f in sales:
        if f.complete:
            qty += f.qty
            commission += f.commission or 0
            delivery += f.delivery or 0
    if qty == 0:
        return {"commission": 0, "delivery": 0}
    return {"commission": round_half_up_div(commission, qty), "delivery": round_half_up_div(delivery, qty)}


def _min_price_fixed_delivery(cost: int, rate_bp: int, delivery_net: int, vat_payer: bool, tax_bp: int | None) -> int:
    """Минимальная цена (целые тенге) при известной доставке на единицу (без НДС): прибыль ≥ 0."""
    price_t = 1
    lo, hi = 1, 100_000_000
    while lo < hi:  # прибыль монотонно растёт с ценой — двоичный поиск по целым тенге
        mid = (lo + hi) // 2
        if unit_profit(mid * 100, cost, rate_bp, vat_payer=vat_payer, tax_bp=tax_bp,
                       delivery_tariff_minor=delivery_net).profit_minor >= 0:
            hi = mid
        else:
            lo = mid + 1
    price_t = lo
    return price_t * 100


def _price_guard(data: ShopData, sales_by_pid: dict[str, list[ItemFact]], pid: str, s, period, ads: dict,
                 vat_payer: bool, tax_bp: int | None) -> tuple[dict | None, dict | None]:
    """Минимальная цена без убытка и подсказка о пороге доставки для одного товара (этап 2: одна функция
    для «Обзора» и карточки товара — цифры совпадают). Формулы прежние (kaspi_tariffs)."""
    today = period.end
    unit_cost = unit_cost_on(data.versions.get(pid, []), today)
    if unit_cost is None or s.sold_qty <= 0 or s.net_sales <= 0:
        return None, None
    unit_cost += round_half_up_div(ads.get(pid, 0), s.sold_qty)
    # QA-FIN-2: средняя цена продажи — по строкам продаж (цена × шт.), без вычета возвратов: net_sales уже
    # уменьшены на возвраты, и 2 × 5 000 ₸ с одним возвратом давали «цену» 2 500 ₸. Плательщику НДС —
    # тоже цена с НДС из фактов, как и раньше.
    sales = sales_by_pid.get(pid, [])
    gross_qty = sum(f.qty for f in sales)
    if gross_qty <= 0:
        return None, None
    price = round_half_up_div(sum(f.unit_price * f.qty for f in sales), gross_qty)
    rate = _rate_for(data, s.product.category, today)
    worst = promo_rate_bp(rate)
    per_unit = _per_unit(sales)
    if per_unit["delivery"] > 0:
        # фактическая доставка на единицу из заказов (неплательщик — с НДС, плательщик — без) точнее тарифа
        fact_net = per_unit["delivery"] if vat_payer else without_vat(per_unit["delivery"])
        min_price = _min_price_fixed_delivery(unit_cost, worst, fact_net, vat_payer, tax_bp)
        if unit_profit(min_price, unit_cost, worst, vat_payer=vat_payer, tax_bp=tax_bp,
                       delivery_tariff_minor=fact_net).profit_minor < 0:
            min_price = None  # QA-FIN-8: безубыточной цены нет (комиссия + налог ≥ 100 %)
        worst_unit = unit_profit(price, unit_cost, worst, vat_payer=vat_payer, tax_bp=tax_bp,
                                 delivery_tariff_minor=fact_net)
    else:  # доставку продавец не платил — прогноз по тарифу Kaspi и порогам суммы заказа
        try:
            min_price = min_price_no_loss(unit_cost, worst, vat_payer=vat_payer, tax_bp=tax_bp)
        except ValueError:  # QA-FIN-8: комиссия + налог ≥ 100 % — безубыточной цены нет, «Обзор» не падает
            min_price = None
        worst_unit = unit_profit(price, unit_cost, worst, vat_payer=vat_payer, tax_bp=tax_bp)
    row = {"product_id": pid, "sku": s.product.sku, "name": s.product.name, "sold_qty": s.sold_qty,
           "avg_price_minor": price, "unit_cost_minor": unit_cost,
           "profit_minor": s.profit, "margin_bp": s.margin_bp,
           "per_unit": per_unit,
           "worst_rate_bp": worst, "worst_unit_profit_minor": worst_unit.profit_minor,
           "min_price_minor": min_price}
    th = threshold_hint(price, unit_cost, rate, vat_payer=vat_payer, tax_bp=tax_bp)
    hint = None if th is None else {
        "product_id": pid, "name": s.product.name, "price_minor": price,
        "threshold_tenge": th.threshold_tenge, "suggested_price_minor": th.suggested_price_minor,
        "gain_per_order_minor": th.gain_minor}
    return row, hint


def product_price_guard(db: DbSession, data: ShopData, facts: list[ItemFact], product_id: str, now: datetime) -> dict:
    """Для карточки товара: то же, что на «Обзоре» (30 дней), плюс склад и буфер автоснятия."""
    from .stock import stock_states

    shop = data.shop
    period = resolve("30d", shop.timezone, now)
    vat_payer = bool(getattr(shop, "vat_payer", False))
    tax_bp = tax_rate_bp_on(data.tax_rates, period.end)
    stats = product_stats(data, facts, period)
    s = stats.get(product_id)
    row = hint = None
    if s is not None:
        row, hint = _price_guard(data, _period_sales(facts, period, product_id), product_id, s, period,
                                 ads_by_product(data, facts, period), vat_payer, tax_bp)
    st = stock_states(db, shop, now, product_id=product_id).get(product_id)
    return {
        "period": {"from": period.start.isoformat(), "to": period.end.isoformat()},
        "vat_payer": vat_payer,
        "avg_price_minor": None if row is None else row["avg_price_minor"],
        "min_price_minor": None if row is None else row["min_price_minor"],
        "worst_rate_bp": None if row is None else row["worst_rate_bp"],
        "threshold_hint": None if hint is None else {k: hint[k] for k in (
            "threshold_tenge", "suggested_price_minor", "gain_per_order_minor")},
        "stock": None if st is None else {
            "current": st.current, "buffer": st.buffer, "for_sale": st.for_sale, "level": st.level,
            "delisted": st.delisted, "example": st.example},
    }


def money_insights(db: DbSession, data: ShopData, facts: list[ItemFact], now: datetime) -> dict:
    from .stock import stock_states

    shop = data.shop
    period = resolve("30d", shop.timezone, now)
    today = period.end
    vat_payer = bool(getattr(shop, "vat_payer", False))
    tax_bp = tax_rate_bp_on(data.tax_rates, today)
    stats = product_stats(data, facts, period)
    ads = ads_by_product(data, facts, period)  # К-38: реклама из «Расходов» — тоже затрата на штуку

    leaks, hints = [], []
    sales_by_pid = _period_sales(facts, period)
    for pid, s in stats.items():
        row, hint = _price_guard(data, sales_by_pid, pid, s, period, ads, vat_payer, tax_bp)
        if row is None:
            continue
        if s.profit is not None and (s.profit < 0 or (s.margin_bp is not None and s.margin_bp <= LEAK_MARGIN_BP)):
            leaks.append(row)
        if hint is not None:
            hints.append(hint)
    leaks.sort(key=lambda r: (r["profit_minor"], r["margin_bp"] if r["margin_bp"] is not None else 0))
    losing = [r for r in leaks if r["profit_minor"] < 0]
    hints.sort(key=lambda h: -h["gain_per_order_minor"])

    # защита от отмен
    orders = [o for o in data.orders if period.start <= local_day(o.created_at, data.tz) <= period.end]
    cancelled_orders = [o for o in orders if o.status == "cancelled"]
    all_cancelled = len(cancelled_orders)
    # причины известны (реальный Kaspi) — против порога считаем только отмены по вине продавца
    reasons_known = bool(cancelled_orders) and all(getattr(o, "cancel_reason", None) for o in cancelled_orders)
    cancelled = (sum(1 for o in cancelled_orders if is_seller_cancel(o.cancel_reason)) if reasons_known
                 else all_cancelled)
    share = round_half_up_div(cancelled * 10_000, len(orders)) if orders else 0
    states = stock_states(db, shop, now)
    protected = sorted((st for st in states.values() if st.delisted or st.for_sale <= 0), key=lambda st: st.name)
    sold_orders = sum(1 for o in orders if o.status in SALE_STATUSES)

    return {
        "period": {"from": period.start.isoformat(), "to": period.end.isoformat()},
        "vat_payer": vat_payer,
        "leaks": {
            "items": leaks[:MAX_LEAKS],
            "count": len(leaks),
            "losing_count": len(losing),
            "month_loss_minor": -sum(r["profit_minor"] for r in losing),  # «за месяц вы теряете N ₸»
            "near_zero_bp": LEAK_MARGIN_BP,
        },
        "threshold_hints": hints[:MAX_HINTS],
        "cancel_protection": {
            "protected_count": len(protected),
            "protected": [{"product_id": st.product_id, "name": st.name, "current": st.current} for st in protected[:10]],
            "preview": bool(getattr(shop, "presentation_mode", False)),
            "orders_count": len(orders),
            "sold_orders_count": sold_orders,
            "cancelled_count": cancelled,
            "all_cancelled_count": all_cancelled,
            "reasons_known": reasons_known,
            "cancel_share_bp": share,
            "kaspi_limit_bp": CANCEL_LIMIT_BP,
            "note": (f"Считаем только отмены по вине продавца (нет в наличии): {cancelled} из {all_cancelled} отмен. "
                     "Отмены покупателем, банком и «не забрал» сюда не входят. Точный показатель — в кабинете Kaspi. "
                     "Порог Kaspi — меньше 3 %, иначе ограничения вплоть до отключения." if reasons_known else
                     "Здесь все отмены, включая отмены покупателем: причина отмены известна не по всем заказам. "
                     "Kaspi считает только отмены по вине продавца (например, «нет в наличии»); ваш показатель — "
                     "в кабинете Kaspi. "
                     "Порог Kaspi — меньше 3 %, иначе ограничения вплоть до отключения."),
        },
        "time_saving": {"ai_card": True, "reply_templates": True},
    }
