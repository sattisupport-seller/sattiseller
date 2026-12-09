import { dateProblem, maskDateInput, moneyProblem, rangeProblem } from './validation';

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

describe('maskDateInput (цифровая клавиатура для дат)', () => {
  test.each([
    ['2', '2'],
    ['2026', '2026'],
    ['20261', '2026-1'],
    ['202611', '2026-11'],
    ['2026111', '2026-11-1'],
    ['20261119', '2026-11-19'],
    ['2026-11-19', '2026-11-19'],
    ['2026111999', '2026-11-19'],
    ['2026-11', '2026-11'],
  ])('%p → %p', (input, out) => expect(maskDateInput(input)).toBe(out));

  test('несуществующая дата — ошибка формата', () => {
    expect(dateProblem('2026-13-01')).toBe('format');
    expect(dateProblem('2026-02-30')).toBe('format');
    expect(dateProblem('2028-02-29')).toBeNull();
  });
});
