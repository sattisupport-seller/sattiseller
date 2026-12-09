import { bufferHidesAll, isFutureDate, purchaseWarning } from './softWarnings';

describe('мягкие предупреждения (Б-7)', () => {
  test('закупка', () => {
    expect(purchaseWarning('', null)).toBeNull();
    expect(purchaseWarning('abc', null)).toBeNull();  // это ошибка формата, не предупреждение
    expect(purchaseWarning('0', null)).toEqual({ kind: 'zero' });
    expect(purchaseWarning('1500', null)).toBeNull();
    expect(purchaseWarning('99 999 999', null)).toEqual({ kind: 'huge' });
    expect(purchaseWarning('9000', 300000)).toEqual({ kind: 'abovePrice', priceMinor: 300000 });  // 9000 ₸ при цене 3000 ₸
    expect(purchaseWarning('8999', 300000)).toBeNull();
  });
  test('дата в будущем', () => {
    expect(isFutureDate('2030-01-01', '2026-12-09')).toBe(true);
    expect(isFutureDate('2026-12-09', '2026-12-09')).toBe(false);
    expect(isFutureDate('2030-01', '2026-12-09')).toBe(false);
  });
  test('буфер и остаток', () => {
    expect(bufferHidesAll(5, 2)).toBe(true);
    expect(bufferHidesAll(2, 2)).toBe(true);
    expect(bufferHidesAll(1, 2)).toBe(false);
    expect(bufferHidesAll(0, 0)).toBe(false);
    expect(bufferHidesAll(3, null)).toBe(false);
  });
});
