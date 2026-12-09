// Календарь без сторонних библиотек (D-9): сетка месяца и выбор диапазона. Даты — строки ГГГГ-ММ-ДД,
// без часовых поясов: «сегодня» передаётся снаружи (todayAlmaty), здесь только арифметика календаря.

export type Ym = { y: number; m: number }; // m: 1–12

const pad = (n: number) => String(n).padStart(2, '0');

export function isoOf(y: number, m: number, d: number): string {
  return `${y}-${pad(m)}-${pad(d)}`;
}

export function ymOf(iso: string): Ym {
  const [y, m] = iso.split('-').map(Number);
  return { y, m };
}

export function addMonths({ y, m }: Ym, delta: number): Ym {
  const idx = y * 12 + (m - 1) + delta;
  return { y: Math.floor(idx / 12), m: (idx % 12) + 1 };
}

export function daysInMonth({ y, m }: Ym): number {
  return new Date(Date.UTC(y, m, 0)).getUTCDate();
}

/** Сетка месяца с понедельника: 6 недель по 7 дней; null — клетки соседних месяцев. */
export function monthGrid(ym: Ym): (string | null)[][] {
  const first = new Date(Date.UTC(ym.y, ym.m - 1, 1)).getUTCDay(); // 0 — воскресенье
  const offset = (first + 6) % 7; // понедельник — 0
  const total = daysInMonth(ym);
  const cells: (string | null)[] = [];
  for (let i = 0; i < offset; i++) cells.push(null);
  for (let d = 1; d <= total; d++) cells.push(isoOf(ym.y, ym.m, d));
  while (cells.length < 42) cells.push(null);
  const weeks: (string | null)[][] = [];
  for (let i = 0; i < 42; i += 7) weeks.push(cells.slice(i, i + 7));
  // Последняя неделя целиком из соседнего месяца — не показываем
  return weeks.filter((w, i) => i < 5 || w.some(Boolean));
}

export type Range = { from: string | null; to: string | null };

/**
 * Нажатие на день при выборе диапазона: первое — начало, второе — конец
 * (если раньше начала — меняем местами), третье — новый диапазон.
 */
export function pickRangeDay(r: Range, day: string): Range {
  if (!r.from || r.to) return { from: day, to: null };
  if (day < r.from) return { from: day, to: r.from };
  return { from: r.from, to: day };
}

export function inRange(day: string, r: Range): boolean {
  if (!r.from) return false;
  const to = r.to ?? r.from;
  return day >= r.from && day <= to;
}

export const MONTHS: Record<'ru' | 'kk', string[]> = {
  ru: ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'],
  kk: ['Қаңтар', 'Ақпан', 'Наурыз', 'Сәуір', 'Мамыр', 'Маусым', 'Шілде', 'Тамыз', 'Қыркүйек', 'Қазан', 'Қараша', 'Желтоқсан'],
};

export const WEEKDAYS: Record<'ru' | 'kk', string[]> = {
  ru: ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'],
  kk: ['Дс', 'Сс', 'Ср', 'Бс', 'Жм', 'Сб', 'Жс'],
};

const MONTHS_GEN_RU = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];

/** «19 ноября 2026» / «2026 ж. 19 қараша» — для подписи выбранной даты. */
export function formatLongDate(iso: string, locale: 'ru' | 'kk' = 'ru'): string {
  const [y, m, d] = iso.split('-').map(Number);
  if (locale === 'kk') return `${y} ж. ${d} ${MONTHS.kk[m - 1].toLowerCase()}`;
  return `${d} ${MONTHS_GEN_RU[m - 1]} ${y}`;
}

/** «2–8 декабря 2026», «28 ноября – 4 декабря 2026», «30 декабря 2026 – 5 января 2027». */
export function formatLongRange(from: string, to: string, locale: 'ru' | 'kk' = 'ru'): string {
  if (from === to) return formatLongDate(from, locale);
  const [y1, m1, d1] = from.split('-').map(Number);
  const [y2, m2] = to.split('-').map(Number);
  if (locale === 'ru' && y1 === y2 && m1 === m2) return `${d1}–${formatLongDate(to, locale)}`;
  if (locale === 'ru' && y1 === y2) return `${d1} ${MONTHS_GEN_RU[m1 - 1]} – ${formatLongDate(to, locale)}`;
  return `${formatLongDate(from, locale)} – ${formatLongDate(to, locale)}`;
}
