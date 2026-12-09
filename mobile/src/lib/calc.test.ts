import { inputToMinor, minorToInput, previewProfitPerSale, sumMinor, unitCostsFromInputs, type SaleEconomics } from './calc';

// Экономика одной продажи — как её отдаёт сервер (числа из server/tests/test_calc_consistency.py,
// там же проверено, что сервер даёт ту же прибыль).
const base: SaleEconomics = {
  avg_price_minor: 1_000_000, // 10 000 ₸
  commission_minor: 125_000, // 12,5 %
  delivery_minor: 109_200, // доставка с НДС
  tax_minor: 30_000, // 3 % упрощёнки
  ads_minor: 0,
};

describe('lib/calc — предпросмотр прибыли с продажи', () => {
  it('обычный товар: цена − затраты − комиссия − доставка − налог', () => {
    const costs = unitCostsFromInputs(['5000', '300', '100', '0', '0']); // 5 400 ₸
    expect(costs).toBe(540_000);
    expect(previewProfitPerSale(base, costs)).toBe(1_000_000 - 540_000 - 125_000 - 109_200 - 30_000);
  });

  it('нулевая цена: прибыль — минус все вычеты, без деления на ноль', () => {
    const zero: SaleEconomics = { avg_price_minor: 0, commission_minor: 0, delivery_minor: 0, tax_minor: 0 };
    expect(previewProfitPerSale(zero, 150_000)).toBe(-150_000);
    expect(previewProfitPerSale(zero, 0)).toBe(0);
  });

  it('очень большие суммы — целые тиыны без потери точности', () => {
    const big: SaleEconomics = {
      avg_price_minor: 999_999_999_900, // ~10 млрд ₸
      commission_minor: 124_999_999_988,
      delivery_minor: 0,
      tax_minor: 29_999_999_997,
    };
    const costs = unitCostsFromInputs(['5000000000']);
    expect(costs).toBe(500_000_000_000);
    const p = previewProfitPerSale(big, costs);
    expect(Number.isSafeInteger(p)).toBe(true);
    expect(p).toBe(999_999_999_900 - 500_000_000_000 - 124_999_999_988 - 29_999_999_997);
  });

  it('скидка: прибыль считается от фактической (сниженной) цены, которую прислал сервер', () => {
    const discounted: SaleEconomics = { ...base, avg_price_minor: 900_000, commission_minor: 112_500, tax_minor: 27_000 };
    const costs = 540_000;
    expect(previewProfitPerSale(discounted, costs)).toBeLessThan(previewProfitPerSale(base, costs));
    expect(previewProfitPerSale(discounted, costs)).toBe(900_000 - 540_000 - 112_500 - 109_200 - 27_000);
  });

  it('реклама из «Расходов» вычитается отдельно (К-38)', () => {
    expect(previewProfitPerSale({ ...base, ads_minor: 20_000 }, 540_000)).toBe(previewProfitPerSale(base, 540_000) - 20_000);
  });

  it('разные категории комиссии Kaspi (7,3 / 12,5 / 15,5 %): комиссия берётся готовой с сервера', () => {
    const rates = [730, 1250, 1550];
    const profits = rates.map((bp) => previewProfitPerSale({ ...base, commission_minor: (base.avg_price_minor * bp) / 10_000 }, 540_000));
    expect(profits[0]).toBeGreaterThan(profits[1]);
    expect(profits[1]).toBeGreaterThan(profits[2]);
    expect(profits[1]).toBe(previewProfitPerSale(base, 540_000));
  });

  it('НДС вкл/выкл: предпросмотр не пересчитывает НДС — использует суммы сервера как есть', () => {
    // плательщик НДС: сервер присылает выручку без НДС и комиссию/доставку без НДС
    const vat: SaleEconomics = { avg_price_minor: 862_069, commission_minor: 109_000, delivery_minor: 94_138, tax_minor: 25_862 };
    expect(previewProfitPerSale(vat, 540_000)).toBe(862_069 - 540_000 - 109_000 - 94_138 - 25_862);
    // без налога (tax_minor = null) — налог не вычитается
    expect(previewProfitPerSale({ ...base, tax_minor: null }, 540_000)).toBe(previewProfitPerSale(base, 540_000) + 30_000);
  });

  it('возврат: в предпросмотр не входит (влияет на прибыль за период, считает сервер), сумма позиций заказа — без него', () => {
    expect(sumMinor([{ g: 380_000 }, { g: 120_000 }], (i) => i.g)).toBe(500_000);
    expect(sumMinor([] as { g: number }[], (i) => i.g)).toBe(0);
  });

  it('ввод: пробелы, запятая, пусто и мусор', () => {
    expect(inputToMinor('1 900,5')).toBe(190_050);
    expect(inputToMinor('')).toBe(0);
    expect(inputToMinor('abc')).toBe(0);
    expect(minorToInput(190_050)).toBe('1900.5');
    expect(minorToInput(500_000)).toBe('5000');
  });
});

describe('этап 2: priceGuardView', () => {
  const { priceGuardView, stockAlert } = require('./calc');
  const g = { vat_payer: true, avg_price_minor: 500000, min_price_minor: 410000, worst_rate_bp: 1300,
    threshold_hint: null, stock: { current: 9, for_sale: 9, level: 't10' } };

  test('нет данных — нет блока', () => {
    expect(priceGuardView(null)).toBeNull();
    expect(priceGuardView(undefined)).toBeNull();
  });
  test('НДС и минимальная цена — как пришли с сервера', () => {
    const v = priceGuardView(g);
    expect(v.vatPayer).toBe(true);
    expect(v.minPriceMinor).toBe(410000);
    expect(v.belowMin).toBe(false);
  });
  test('цена ниже минимальной — убыток; ровно минимальная — не убыток', () => {
    expect(priceGuardView(g, 409999).belowMin).toBe(true);
    expect(priceGuardView(g, 410000).belowMin).toBe(false);
    expect(priceGuardView({ ...g, min_price_minor: null }, 1).belowMin).toBe(false);
  });
  test('буфер по умолчанию 0', () => {
    expect(priceGuardView(g).stock).toEqual({ current: 9, buffer: 0, forSale: 9, alert: 'low', delisted: false });
  });
  test('уровни склада 10/5/3 и 0 от сервера', () => {
    expect(stockAlert('t10')).toBe('low');
    expect(stockAlert('t5')).toBe('low');
    expect(stockAlert('t3')).toBe('low');
    expect(stockAlert('out')).toBe('out');
    expect(stockAlert(null)).toBeNull();
    expect(stockAlert(undefined)).toBeNull();
  });
});
