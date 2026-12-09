// QA-аудит 10.12.2026: календарь и периоды в приложении — чистые функции (lib/calendar, lib/format, lib/validation).
// Ожидаемые значения посчитаны независимо (через Date.UTC / Intl), а не функциями приложения.
// Найденные ошибки — test.failing с номером QA-AN-n (QA_AUDIT/ANALYTICS_AUDIT.md).
import { addMonths, daysInMonth, inRange, isoOf, monthGrid, pickRangeDay, ymOf, type Range } from '@/lib/calendar';
import { formatDayLabel, formatPeriodRange, todayAlmaty } from '@/lib/format';
import { rangeProblem } from '@/lib/validation';

const weekdayMon0 = (iso: string) => {
  const [y, m, d] = iso.split('-').map(Number);
  return (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7; // понедельник — 0
};

describe('monthGrid: сетка с понедельника', () => {
  const months: [number, number][] = [];
  for (let y = 2026; y <= 2028; y++) for (let m = 1; m <= 12; m++) months.push([y, m]);

  test.each(months)('%i-%i: каждый день ровно один раз, в своём столбце, по порядку', (y, m) => {
    const weeks = monthGrid({ y, m });
    expect(weeks.length === 5 || weeks.length === 6 || weeks.length === 4).toBe(true);
    weeks.forEach((w) => expect(w).toHaveLength(7));
    const days: string[] = [];
    weeks.forEach((w) => w.forEach((d, col) => {
      if (d) {
        expect(weekdayMon0(d)).toBe(col);
        days.push(d);
      }
    }));
    const expected = Array.from({ length: new Date(Date.UTC(y, m, 0)).getUTCDate() }, (_, i) => isoOf(y, m, i + 1));
    expect(days).toEqual(expected);
  });

  test('месяц с воскресенья (февраль 2026): 1-е число в последнем столбце', () => {
    const weeks = monthGrid({ y: 2026, m: 2 });
    expect(weeks[0]).toEqual([null, null, null, null, null, null, '2026-02-01']);
    expect(weeks).toHaveLength(5);
  });

  test('месяц с воскресенья на 31 день (март 2026): 6 недель', () => {
    const weeks = monthGrid({ y: 2026, m: 3 });
    expect(weeks).toHaveLength(6);
    expect(weeks[5][1]).toBe('2026-03-31');
  });

  test('високосный февраль 2028: 29 дней, 29-е — вторник', () => {
    expect(daysInMonth({ y: 2028, m: 2 })).toBe(29);
    expect(daysInMonth({ y: 2027, m: 2 })).toBe(28);
    expect(daysInMonth({ y: 2100, m: 2 })).toBe(28);
    expect(daysInMonth({ y: 2000, m: 2 })).toBe(29);
    const cells = monthGrid({ y: 2028, m: 2 }).flat();
    expect(cells.filter(Boolean)).toHaveLength(29);
    expect(weekdayMon0('2028-02-29')).toBe(1);
  });

  test.failing('QA-AN-6: февраль 2027 (с понедельника, 28 дней) — без пустой пятой строки', () => {
    const weeks = monthGrid({ y: 2027, m: 2 });
    expect(weeks.every((w) => w.some(Boolean))).toBe(true);
  });
});

describe('addMonths / ymOf', () => {
  test('через границу года в обе стороны', () => {
    expect(addMonths({ y: 2026, m: 12 }, 1)).toEqual({ y: 2027, m: 1 });
    expect(addMonths({ y: 2027, m: 1 }, -1)).toEqual({ y: 2026, m: 12 });
    expect(addMonths({ y: 2027, m: 1 }, -13)).toEqual({ y: 2025, m: 12 });
    expect(addMonths({ y: 2026, m: 3 }, 24)).toEqual({ y: 2028, m: 3 });
    expect(ymOf('2028-02-29')).toEqual({ y: 2028, m: 2 });
  });
});

describe('выбор диапазона', () => {
  const tap = (days: string[]) => days.reduce<Range>((r, d) => pickRangeDay(r, d), { from: null, to: null });

  test('начало, конец, перестановка, третье нажатие — новый диапазон', () => {
    expect(tap(['2026-12-05'])).toEqual({ from: '2026-12-05', to: null });
    expect(tap(['2026-12-05', '2026-12-09'])).toEqual({ from: '2026-12-05', to: '2026-12-09' });
    expect(tap(['2026-12-09', '2026-11-28'])).toEqual({ from: '2026-11-28', to: '2026-12-09' });
    expect(tap(['2026-12-05', '2026-12-09', '2026-12-01'])).toEqual({ from: '2026-12-01', to: null });
    expect(tap(['2026-12-05', '2026-12-05'])).toEqual({ from: '2026-12-05', to: '2026-12-05' });
  });

  test('через границу года и високосный день', () => {
    const r = tap(['2028-01-02', '2027-12-30']);
    expect(r).toEqual({ from: '2027-12-30', to: '2028-01-02' });
    expect(inRange('2027-12-31', r)).toBe(true);
    expect(inRange('2028-01-03', r)).toBe(false);
    expect(inRange('2028-02-29', { from: '2028-02-28', to: '2028-03-01' })).toBe(true);
    expect(inRange('2026-12-05', { from: '2026-12-05', to: null })).toBe(true);
  });

  test('проверка своего периода перед запросом', () => {
    expect(rangeProblem('2028-02-29', '2028-02-29')).toBeNull();
    expect(rangeProblem('2027-02-29', '2027-03-01')).toBe('format');
    expect(rangeProblem('2026-12-10', '2026-12-01')).toBe('order');
    expect(rangeProblem('2026-1-1', '2026-01-02')).toBe('format');
  });
});

describe('todayAlmaty: смена дня в полночь по Алматы (UTC+5)', () => {
  test.each([
    ['2026-12-09T18:59:59.999Z', '2026-12-09'],
    ['2026-12-09T19:00:00.000Z', '2026-12-10'],
    ['2027-12-31T18:59:59.000Z', '2027-12-31'],
    ['2027-12-31T19:00:00.000Z', '2028-01-01'],
    ['2028-02-28T19:00:00.000Z', '2028-02-29'],
    ['2028-02-29T19:00:00.000Z', '2028-03-01'],
  ])('%s → %s', (instant, day) => {
    expect(todayAlmaty(new Date(instant))).toBe(day);
  });

  test('совпадает с часовым поясом Asia/Almaty из Intl (2025–2028)', () => {
    const fmt = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Almaty', year: 'numeric', month: '2-digit', day: '2-digit' });
    // старые данные часовых поясов (до 2024a) дают UTC+6 — тогда сравнение бессмысленно
    if (fmt.format(new Date('2025-06-01T18:30:00Z')) !== '2025-06-01') return;
    let t = Date.UTC(2025, 0, 1, 0, 17);
    const end = Date.UTC(2028, 11, 31);
    while (t < end) {
      const d = new Date(t);
      expect(todayAlmaty(d)).toBe(fmt.format(d));
      t += 7 * 3600_000 + 13 * 60_000; // шаг не кратен суткам — попадаем на все часы
    }
  });
});

describe('подписи периодов', () => {
  test('день прошлого года подписан с годом', () => {
    expect(formatDayLabel('2026-12-31', '2027-01-01')).toContain('2026');
    expect(formatDayLabel('2027-01-01', '2027-01-01')).toBe('сегодня');
  });

  test.failing('QA-AN-7: период за год и сравнение с прошлым годом подписаны одинаково (нет года)', () => {
    const cur = formatPeriodRange('2026-01-01', '2026-12-31');
    const prev = formatPeriodRange('2025-01-01', '2025-12-31');
    expect(cur).not.toBe(prev);
  });
});
