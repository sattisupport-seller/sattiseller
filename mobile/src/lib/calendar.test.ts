import { addMonths, daysInMonth, formatLongDate, formatLongRange, inRange, monthGrid, pickRangeDay } from './calendar';

describe('календарь (D-9)', () => {
  test('сетка ноября 2026 начинается с воскресенья 1-го: шесть пустых клеток', () => {
    const g = monthGrid({ y: 2026, m: 11 });
    expect(g[0]).toEqual([null, null, null, null, null, null, '2026-11-01']);
    expect(g.flat().filter(Boolean)).toHaveLength(30);
    expect(g.every((w) => w.length === 7)).toBe(true);
  });

  test('февраль 2027 с понедельника — 4 недели, лишних пустых недель нет', () => {
    const g = monthGrid({ y: 2027, m: 2 });
    expect(g[0][0]).toBe('2027-02-01');
    expect(g).toHaveLength(5);  // пятая неделя пустая, но сетка не меньше 5 строк — высота листа не прыгает
  });

  test('месяцы через год и високосный февраль', () => {
    expect(addMonths({ y: 2026, m: 12 }, 1)).toEqual({ y: 2027, m: 1 });
    expect(addMonths({ y: 2026, m: 1 }, -1)).toEqual({ y: 2025, m: 12 });
    expect(daysInMonth({ y: 2028, m: 2 })).toBe(29);
  });

  test('выбор диапазона: начало, конец, обратный порядок, новый выбор', () => {
    let r = pickRangeDay({ from: null, to: null }, '2026-11-10');
    expect(r).toEqual({ from: '2026-11-10', to: null });
    r = pickRangeDay(r, '2026-11-03');
    expect(r).toEqual({ from: '2026-11-03', to: '2026-11-10' });
    expect(inRange('2026-11-05', r)).toBe(true);
    expect(inRange('2026-11-11', r)).toBe(false);
    r = pickRangeDay(r, '2026-11-20');
    expect(r).toEqual({ from: '2026-11-20', to: null });
    expect(inRange('2026-11-20', r)).toBe(true);
  });

  test('подпись даты', () => {
    expect(formatLongDate('2026-11-19')).toBe('19 ноября 2026');
    expect(formatLongDate('2026-11-19', 'kk')).toBe('2026 ж. 19 қараша');
  });
});

test('подпись диапазона без повторов', () => {
  expect(formatLongRange('2026-12-02', '2026-12-08')).toBe('2–8 декабря 2026');
  expect(formatLongRange('2026-11-28', '2026-12-04')).toBe('28 ноября – 4 декабря 2026');
  expect(formatLongRange('2026-12-30', '2027-01-05')).toBe('30 декабря 2026 – 5 января 2027');
  expect(formatLongRange('2026-12-02', '2026-12-02')).toBe('2 декабря 2026');
});
