// D-9: календарь вместо ввода дат — выбор дня, диапазон, дни после «сегодня» недоступны.
import { fireEvent, render, screen } from '@testing-library/react-native';
import { useState } from 'react';

import { MonthCalendar } from '@/components/ui/Calendar';
import { pickRangeDay, type Range } from '@/lib/calendar';

jest.mock('@/session/SessionProvider', () => ({ useSession: () => ({ locale: 'ru' }) }));

function RangeHarness({ onChange }: { onChange: (r: Range) => void }) {
  const [r, setR] = useState<Range>({ from: null, to: null });
  return <MonthCalendar value={r} initial="2026-11-19" maxDate="2026-11-19"
    onPickDay={(d) => { const n = pickRangeDay(r, d); setR(n); onChange(n); }} />;
}

test('диапазон: два нажатия задают начало и конец', async () => {
  const onChange = jest.fn();
  await render(<RangeHarness onChange={onChange} />);
  expect(screen.getByText('Ноябрь 2026')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: '10 ноября 2026' }));
  await fireEvent.press(screen.getByRole('button', { name: '3 ноября 2026' }));
  expect(onChange).toHaveBeenLastCalledWith({ from: '2026-11-03', to: '2026-11-10' });
});

test('дни после maxDate и следующий месяц недоступны; предыдущий месяц листается', async () => {
  const onChange = jest.fn();
  await render(<RangeHarness onChange={onChange} />);
  await fireEvent.press(screen.getByRole('button', { name: '25 ноября 2026' }));
  expect(onChange).not.toHaveBeenCalled();
  expect(screen.getByRole('button', { name: 'Следующий месяц' })).toBeDisabled();
  await fireEvent.press(screen.getByRole('button', { name: 'Предыдущий месяц' }));
  expect(screen.getByText('Октябрь 2026')).toBeTruthy();
});
