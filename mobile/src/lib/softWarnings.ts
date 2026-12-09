// Б-7: мягкие предупреждения при вводе — сохранение не блокируют, только просят проверить цифру.
// Пороги — только подсказка в интерфейсе, на расчёты не влияют (DECISIONS D-16).
import { inputToMinor } from './calc';
import { isMoneyInput } from './format';

/** Закупка от 10 млн ₸ за штуку — почти наверняка лишний ноль. */
export const HUGE_PURCHASE_MINOR = 10_000_000 * 100;
/** Закупка дороже цены продажи в 3 раза и больше — вероятна ошибка (цена партии вместо штуки, лишний ноль). */
export const ABOVE_PRICE_FACTOR = 3;

export type PurchaseWarning = { kind: 'zero' } | { kind: 'abovePrice'; priceMinor: number } | { kind: 'huge' };

export function purchaseWarning(text: string, refPriceMinor?: number | null): PurchaseWarning | null {
  if (text.trim() === '' || !isMoneyInput(text)) return null;
  const minor = inputToMinor(text);
  if (minor === 0) return { kind: 'zero' };
  if (refPriceMinor && refPriceMinor > 0 && minor >= refPriceMinor * ABOVE_PRICE_FACTOR) return { kind: 'abovePrice', priceMinor: refPriceMinor };
  if (minor >= HUGE_PURCHASE_MINOR) return { kind: 'huge' };
  return null;
}

/** Дата начала затрат позже сегодняшней (по Алматы): до неё считаются прежние затраты. */
export function isFutureDate(iso: string, todayIso: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(iso) && iso > todayIso;
}

/** Буфер не меньше остатка: товар снимается с продажи, когда остаток не больше буфера (stock.bufferHint). */
export function bufferHidesAll(buffer: number, current: number | null | undefined): boolean {
  return current != null && buffer > 0 && buffer >= current;
}
