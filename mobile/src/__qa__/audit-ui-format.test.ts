// QA-аудит UI 10.12.2026 (QA_AUDIT/MOBILE_UI_AUDIT.md): чистые помощники форматирования, от которых зависит вёрстка.
// Ошибки — test.failing с номером QA-UI-n.
import { formatLongDate, formatLongRange, monthGrid, MONTHS, WEEKDAYS } from '@/lib/calendar';
import { formatMoney, formatMoneyShort, groupDigits } from '@/lib/format';

const NBSP = ' ';

describe('деньги не переносятся посреди числа', () => {
  test('разряды и знак ₸ через неразрывный пробел', () => {
    const s = formatMoney(99_999_999_900); // 999 999 999 ₸
    expect(s).toBe(`999${NBSP}999${NBSP}999${NBSP}₸`);
    expect(s).not.toMatch(/ /); // обычных пробелов нет — строка не разорвётся на две
  });

  test('минус — типографский U+2212, плюс в режиме auto', () => {
    expect(formatMoney(-228_100)).toBe(`−2${NBSP}281${NBSP}₸`);
    expect(formatMoney(204_000, 'auto')).toBe(`+2${NBSP}040${NBSP}₸`);
  });

  test('groupDigits для 12 знаков', () => {
    expect(groupDigits(100_000_095_000)).toBe(`100${NBSP}000${NBSP}095${NBSP}000`);
  });
});

describe('сокращённые суммы для KPI (узкие карточки 2×2 и MiniKpi)', () => {
  test('1,25 млн ₸', () => {
    expect(formatMoneyShort(99_999_999_900, 'kpi')).toBe(`1,00${NBSP}млрд${NBSP}₸`);
    expect(formatMoneyShort(125_000_000, 'kpi')).toBe(`1,25${NBSP}млн${NBSP}₸`);
  });

  // QA-UI-9: от миллиарда тенге «млн» печатается без разрядов: «1000,00 млн ₸», «12345,68 млн ₸» —
  // строка длиннее полной суммы, в карточке KPI 2×2 на 360 pt ужимается/обрезается. Ожидаем «1 000 млн ₸» или «1 млрд ₸».
  test('QA-UI-9: 999 999 999 ₸ в KPI — с разрядами или в млрд', () => {
    const s = formatMoneyShort(99_999_999_900, 'kpi');
    expect(s).not.toMatch(/\d{4}/);
  });

  test('QA-UI-9: 12 345 678 900 ₸ в KPI не длиннее 12 символов', () => {
    const s = formatMoneyShort(1_234_567_890_000, 'kpi');
    expect(s.length).toBeLessThanOrEqual(12);
  });
});

describe('календарь: подписи помещаются в одну строку', () => {
  test('названия месяцев и дней недели — по 12 и 7, дни недели не длиннее 2 букв (7 колонок по 46 pt на 360)', () => {
    expect(MONTHS.ru).toHaveLength(12);
    expect(WEEKDAYS.ru).toHaveLength(7);
    WEEKDAYS.ru.forEach((w) => expect(w.length).toBeLessThanOrEqual(2));
  });

  test('подпись диапазона через границу года', () => {
    expect(formatLongRange('2026-12-30', '2027-01-05')).toBe('30 декабря 2026 – 5 января 2027');
    expect(formatLongDate('2026-12-10')).toBe('10 декабря 2026');
  });

  // QA-UI-10: месяц ровно из 4 недель (февраль 2027, с понедельника, 28 дней) рисуется с пустой 5-й строкой:
  // фильтр в monthGrid оставляет первые 5 недель всегда. Косметика — лишние 48 pt высоты листа.
  test.failing('QA-UI-10: февраль 2027 — 4 строки без пустой', () => {
    const weeks = monthGrid({ y: 2027, m: 2 });
    expect(weeks.every((w) => w.some(Boolean))).toBe(true);
  });
});
