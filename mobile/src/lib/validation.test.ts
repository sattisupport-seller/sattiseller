import { dateProblem, moneyProblem, rangeProblem } from './validation';

describe('moneyProblem (Б-7: причина ошибки суммы)', () => {
  test.each([
    ['', 'empty'],
    ['  ', 'empty'],
    ['1500', null],
    ['1 500,50', null],
    ['12.5777', 'decimals'],
    ['-5', 'negative'],
    ['1234567890', 'tooBig'],
    ['200hello', 'format'],
    ['12,3,4', 'format'],
  ])('%p → %p', (input, expected) => {
    expect(moneyProblem(input)).toBe(expected);
  });
});

describe('даты', () => {
  test('формат', () => {
    expect(dateProblem('2026-11-19')).toBeNull();
    expect(dateProblem('19.11.2026')).toBe('format');
  });
  test('диапазон', () => {
    expect(rangeProblem('2026-11-01', '2026-11-30')).toBeNull();
    expect(rangeProblem('2026-11-30', '2026-11-01')).toBe('order');
    expect(rangeProblem('2026-11', '2026-11-01')).toBe('format');
  });
});

describe('несуществующие даты', () => {
  test('несуществующая дата — ошибка формата', () => {
    expect(dateProblem('2026-13-01')).toBe('format');
    expect(dateProblem('2026-02-30')).toBe('format');
    expect(dateProblem('2028-02-29')).toBeNull();
  });
});
