// Расходы (1.11, 22.11): сумма с проверкой, период, сохранение расхода выбранного вида.
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const mockSave = jest.fn(async (..._args: unknown[]) => ({}));

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()) }));
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), back: jest.fn(), replace: jest.fn() }),
  useLocalSearchParams: () => ({}),
  Stack: { Screen: () => null },
}));
jest.mock('@/components/ui/Overlays', () => ({ ...jest.requireActual('@/components/ui/Overlays'), useToast: () => ({ show: jest.fn() }) }));
jest.mock('@/session/SessionProvider', () => ({ useSession: () => ({ shopId: 'shop-1', isDemo: true, locale: 'ru' }) }));
jest.mock('@/api/hooks', () => {
  const m = require('./screenMocks');
  return m.hooksMock({
    useExpenses: () => m.hookResult({ data: { items: [] } }),
    useSaveExpense: () => m.hookResult({ mutateAsync: mockSave }),
    useProducts: () => m.hookResult({ data: { pages: [{ items: [
      { product_id: 'p1', sku: '908017688', name: 'TOOLNEX 1ULTRA черный' },
      { product_id: 'p2', sku: '504708424', name: 'TOOLNEX 1ULTRA графит' }] }] } }),
  });
});

const ExpensesScreen = require('@/app/settings/expenses').default;

function renderExpenses() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><ExpensesScreen /></QueryClientProvider>);
}

beforeEach(() => mockSave.mockClear());

test('пустая или неверная сумма не сохраняется', async () => {
  await renderExpenses();
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  expect(await screen.findByText('Укажите закупочную цену')).toBeTruthy();  // сообщение об ошибке суммы (cost.invalid)
  expect(mockSave).not.toHaveBeenCalled();
});

test('сумма с пробелами и запятой сохраняется как расход на рекламу за выбранный период', async () => {
  await renderExpenses();
  await fireEvent.changeText(screen.getByLabelText('Сумма'), '12 500,50');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledTimes(1));
  const payload = mockSave.mock.calls[0][0] as { kind: string; amount: string; period_start: string; period_end: string };
  expect(payload.kind).toBe('ads');
  expect(payload.amount).toBe('12500.50');
  expect(payload.period_start <= payload.period_end).toBe(true);
});

test('К-37: реклама в процентах от оборота — уходит полем percent, неверный процент не сохраняется', async () => {
  await renderExpenses();
  await fireEvent.press(screen.getByText('% от оборота'));
  await fireEvent.changeText(screen.getByLabelText('Процент от оборота'), '150');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  expect(await screen.findByText(/Процент от 0 до 100/)).toBeTruthy();
  expect(mockSave).not.toHaveBeenCalled();
  await fireEvent.changeText(screen.getByLabelText('Процент от оборота'), '2,5');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledTimes(1));
  const payload = mockSave.mock.calls[0][0] as { kind: string; amount?: string; percent?: string };
  expect(payload.kind).toBe('ads');
  expect(payload.percent).toBe('2.5');
  expect(payload.amount).toBeUndefined();
});

test('К-38: реклама конкретного товара — уходит с product_id; без выбора — на все товары', async () => {
  await renderExpenses();
  await fireEvent.changeText(screen.getByLabelText('Сумма'), '50000');
  await fireEvent.press(screen.getByRole('button', { name: 'Товар: Все товары — по доле продаж' }));
  await fireEvent.press(screen.getByText('TOOLNEX 1ULTRA графит'));
  expect(screen.getByRole('button', { name: 'Товар: TOOLNEX 1ULTRA графит' })).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledTimes(1));
  expect(mockSave.mock.calls[0][0]).toEqual(expect.objectContaining({ kind: 'ads', amount: '50000', product_id: 'p2' }));
});

test('К-38: без выбора товара реклама уходит на все товары (product_id: null)', async () => {
  await renderExpenses();
  await fireEvent.changeText(screen.getByLabelText('Сумма'), '1000');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledTimes(1));
  expect(mockSave.mock.calls[0][0]).toEqual(expect.objectContaining({ product_id: null }));
});
