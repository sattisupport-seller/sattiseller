// Единственное место в приложении, где есть арифметика денег (ЭТАП 2, CALC_MAP.md).
//
// Правило проекта (CLAUDE.md, «Деньги»): считает сервер, приложение форматирует. Все суммы на экранах —
// готовые поля ответа API (server/app/finance.py — факт, server/app/kaspi_tariffs.py — прогноз).
// Здесь — только то, что нужно показать ДО сохранения на сервер: предпросмотр «Прибыль с продажи»
// в форме затрат (К-38) и итог строк заказа. Формулы не новые — это повтор серверных, см. ссылки.
// Деньги — целые тиыны.

/** Поля экономики одной продажи из ответа сервера (product.economics), которые нужны предпросмотру. */
export type SaleEconomics = {
  avg_price_minor: number;
  commission_minor: number;
  delivery_minor: number;
  tax_minor?: number | null;
  ads_minor?: number | null;
};

/**
 * «1 900,5» → 190050 тиынов. Пустое или неверное — 0.
 * Только для предпросмотра: при сохранении сумму проверяет isMoneyInput и пересчитывает сервер.
 */
export function inputToMinor(text: string): number {
  const v = Number(text.replace(/[\s ]/g, '').replace(',', '.'));
  return Number.isFinite(v) ? Math.round(v * 100) : 0;
}

/** 190050 → «1900.5»: значение для поля ввода (без пробелов, точка). */
export function minorToInput(minor: number): string {
  return minor % 100 === 0 ? String(minor / 100) : (minor / 100).toFixed(2).replace(/0$/, '');
}

/** Затраты на единицу из полей формы: закупка, доставка до склада, упаковка, прочее, маркетинг. */
export function unitCostsFromInputs(inputs: string[]): number {
  return inputs.reduce((s, v) => s + inputToMinor(v), 0);
}

/**
 * Прибыль с одной продажи при новых затратах (предпросмотр К-38).
 * = средняя цена − затраты на единицу − реклама из «Расходов» − комиссия Kaspi − доставка − налог.
 * Та же формула, что на сервере: finance.sale_result (gross − landed − commission − delivery − tax)
 * и reports.py economics.profit_per_unit_minor (минус реклама на штуку). Цена, комиссия, доставка и налог
 * берутся готовыми с сервера (с учётом «Я плательщик НДС»), здесь они не пересчитываются.
 */
export function previewProfitPerSale(econ: SaleEconomics, unitCostsMinor: number): number {
  return econ.avg_price_minor - unitCostsMinor - (econ.ads_minor ?? 0) - econ.commission_minor - econ.delivery_minor
    - (econ.tax_minor ?? 0);
}

/** Сумма позиций заказа (для подписи «итого»); каждая позиция — уже посчитанный сервером gross_minor. */
export function sumMinor<T>(items: T[], pick: (item: T) => number): number {
  return items.reduce((s, i) => s + pick(i), 0);
}
