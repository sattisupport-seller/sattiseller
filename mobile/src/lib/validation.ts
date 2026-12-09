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

export function dateProblem(text: string): 'format' | null {
  return ISO.test(text) ? null : 'format';
}

export function rangeProblem(from: string, to: string): DateProblem | null {
  if (!ISO.test(from) || !ISO.test(to)) return 'format';
  if (from > to) return 'order';
  return null;
}

/** Ключ i18n для проблемы с суммой: validation.money_<problem>. */
export function moneyProblemKey(p: MoneyProblem): `validation.money_${MoneyProblem}` {
  return `validation.money_${p}`;
}
