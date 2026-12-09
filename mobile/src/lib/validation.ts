// Б-7: причина, по которой поле не прошло проверку, — чтобы текст ошибки говорил, что исправить.
// Правила те же, что и раньше (isMoneyInput, ISO-дата): здесь только объяснение, почему не подошло.
import { isMoneyInput } from './format';

export type MoneyProblem = 'empty' | 'negative' | 'decimals' | 'tooBig' | 'format';

export function moneyProblem(text: string): MoneyProblem | null {
  const v = text.replace(/[\s ]/g, '');
  if (v === '') return 'empty';
  if (isMoneyInput(v)) return null;
  if (/^-/.test(v)) return 'negative';
  if (/^\d+[.,]\d{3,}$/.test(v)) return 'decimals';
  if (/^\d{10,}([.,]\d*)?$/.test(v)) return 'tooBig';
  return 'format';
}

export type DateProblem = 'format' | 'order';

const ISO = /^\d{4}-\d{2}-\d{2}$/;

/** ГГГГ-ММ-ДД и такая дата есть в календаре (не 2026-13-40). */
function isRealDate(text: string): boolean {
  if (!ISO.test(text)) return false;
  const [y, m, d] = text.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d;
}

export function dateProblem(text: string): 'format' | null {
  return isRealDate(text) ? null : 'format';
}

export function rangeProblem(from: string, to: string): DateProblem | null {
  if (!isRealDate(from) || !isRealDate(to)) return 'format';
  if (from > to) return 'order';
  return null;
}

/** Ключ i18n для проблемы с суммой: validation.money_<problem>. */
export function moneyProblemKey(p: MoneyProblem): `validation.money_${MoneyProblem}` {
  return `validation.money_${p}`;
}

/**
 * Б-7: поле даты с цифровой клавиатурой (на Android «numbers-and-punctuation» открывает буквенную).
 * Оставляем только цифры (до 8) и сами ставим дефисы: 20261119 → 2026-11-19. Вставка «2026-11-19» тоже работает.
 */
export function maskDateInput(text: string): string {
  const d = text.replace(/\D/g, '').slice(0, 8);
  if (d.length <= 4) return d;
  if (d.length <= 6) return `${d.slice(0, 4)}-${d.slice(4)}`;
  return `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6)}`;
}
