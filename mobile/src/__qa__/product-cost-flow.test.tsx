// Себестоимость товара (1.11, 22.11): закупка обязательна; затраты сохраняются с выбранным режимом применения.
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const mockSave = jest.fn(async (..._a: unknown[]) => ({ id: 'v1' }));

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()) }));
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), back: jest.fn(), replace: jest.fn() }),
  useLocalSearchParams: () => ({ id: 'p1' }),
  Stack: { Screen: () => null },
}));
jest.mock('@/components/ui/Overlays', () => ({ ...jest.requireActual('@/components/ui/Overlays'), useToast: () => ({ show: jest.fn() }) }));
jest.mock('@/session/SessionProvider', () => ({ useSession: () => ({ shopId: 'shop-1', isDemo: false, locale: 'ru' }) }));
jest.mock('@/api/hooks', () => {
  const m = require('./screenMocks');
  return m.hooksMock({
    useProduct: () => m.hookResult({ data: { product: { product_id: 'p1', sku: 'D007', name: 'Термокружка', sold_qty: 0 } } }),
    useCostVersions: () => m.hookResult({ data: { items: [] } }),
    useSaveCost: () => m.hookResult({ mutateAsync: mockSave }),
    useCancelCost: () => m.hookResult({ mutate: jest.fn() }),
    useMissingCosts: () => m.hookResult({ data: { items: [
      { product_id: 'p1', sku: 'D007', name: 'Термокружка', needs_cost: true, needs_stock: true, stock_hint: null }] } }),
  });
});

const CostScreen = require('@/app/product/cost/[id]').default;

function renderScreen() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><CostScreen /></QueryClientProvider>);
}

beforeEach(() => mockSave.mockClear());

test('К-24: без остатка затраты не сохраняются; с остатком — уходят вместе', async () => {
  await renderScreen();
  await fireEvent.changeText(screen.getByLabelText('Закупка'), '2800');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  expect((await screen.findAllByText('Укажите остаток (0 — можно)')).length).toBeGreaterThan(0); // у поля и у кнопки «Сохранить» (f5886eb)
  expect(mockSave).not.toHaveBeenCalled();
  await fireEvent.changeText(screen.getByLabelText('Остаток сейчас, шт.'), '5');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledWith(expect.objectContaining({ purchase: '2800', stock_qty: 5 })));
});

test('без закупки затраты не сохраняются', async () => {
  await renderScreen();
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  expect((await screen.findAllByText('Укажите закупочную цену')).length).toBeGreaterThan(0); // у поля и у кнопки «Сохранить»
  expect(mockSave).not.toHaveBeenCalled();
});

test('закупка с запятой и доставка сохраняются для всей истории', async () => {
  await renderScreen();
  await fireEvent.changeText(screen.getByLabelText('Закупка'), '1 900,5');
  await fireEvent.changeText(screen.getByLabelText('Доставка до склада'), '150');
  await fireEvent.changeText(screen.getByLabelText('Остаток сейчас, шт.'), '0');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledWith({
    purchase: '1900.5',
    delivery_to_warehouse: '150',
    packaging: '0',
    other: '0',
    marketing: '0',
    apply_to_history: true,
    effective_from: null,
    stock_qty: 0,
  }));
});

test('Б-7: без сети — понятный текст по-русски и «Повторить», повтор отправляет снова', async () => {
  const { ApiError } = require('@/api/client');
  mockSave.mockRejectedValueOnce(new ApiError(0, 'network', 'TypeError: fetch failed: java.net.ConnectException'));
  await renderScreen();
  await fireEvent.changeText(screen.getByLabelText('Закупка'), '2800');
  await fireEvent.changeText(screen.getByLabelText('Остаток сейчас, шт.'), '5');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  expect(await screen.findByText(/Нет связи с сервером — изменения не сохранены/)).toBeTruthy();
  expect(screen.queryByText(/ConnectException/)).toBeNull();
  await fireEvent.press(screen.getByRole('button', { name: 'Повторить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(screen.queryByText(/Нет связи с сервером/)).toBeNull());
});

test('Б-7: отказ сервера (422) — его текст без «Повторить»', async () => {
  const { ApiError } = require('@/api/client');
  mockSave.mockRejectedValueOnce(new ApiError(422, 'validation', 'Дата начала раньше первой продажи'));
  await renderScreen();
  await fireEvent.changeText(screen.getByLabelText('Закупка'), '2800');
  await fireEvent.changeText(screen.getByLabelText('Остаток сейчас, шт.'), '5');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  expect(await screen.findByText('Дата начала раньше первой продажи')).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Повторить' })).toBeNull();
});

test.each([
  ['12.5777', 'Не больше двух знаков после запятой, например 1 500,50'],
  ['-5', 'Сумма не может быть отрицательной'],
  ['1234567890', 'Слишком большая сумма — не больше 999 999 999 ₸'],
])('Б-7: закупка %p — текст по причине', async (input, text) => {
  await renderScreen();
  await fireEvent.changeText(screen.getByLabelText('Закупка'), input);
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  expect((await screen.findAllByText(text)).length).toBeGreaterThan(0);
  expect(screen.queryByText(/Проверьте интернет/)).toBeNull();
  expect(mockSave).not.toHaveBeenCalled();
});

test('Б-7: мусор в «Доставке» — называем поле, а не «проверьте интернет»', async () => {
  await renderScreen();
  await fireEvent.changeText(screen.getByLabelText('Закупка'), '2800');
  await fireEvent.changeText(screen.getByLabelText('Доставка до склада'), '200hello');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  expect((await screen.findAllByText('«Доставка до склада»: Только цифры, например 1 500 или 1 500,50')).length).toBeGreaterThan(0);
  expect(mockSave).not.toHaveBeenCalled();
});

test('Б-7: закупка 0 — мягкое предупреждение, сохранение проходит', async () => {
  await renderScreen();
  await fireEvent.changeText(screen.getByLabelText('Закупка'), '0');
  expect(await screen.findByTestId('cost-purchase-warning')).toBeTruthy();
  await fireEvent.changeText(screen.getByLabelText('Остаток сейчас, шт.'), '1');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledWith(expect.objectContaining({ purchase: '0' })));
});

test('Б-7: огромная закупка и дата в будущем — предупреждения, сохранение проходит', async () => {
  await renderScreen();
  await fireEvent.changeText(screen.getByLabelText('Закупка'), '99 999 999');
  expect(await screen.findByText(/Очень большая закупка за штуку/)).toBeTruthy();
  await fireEvent.changeText(screen.getByLabelText('Остаток сейчас, шт.'), '1');
  await fireEvent.press(screen.getByRole('radio', { name: 'Выбрать дату' }));
  // D-9: дата выбирается в календаре — следующий месяц, 15-е число
  const { addMonths, ymOf, isoOf, formatLongDate } = require('@/lib/calendar');
  const { todayAlmaty } = require('@/lib/format');
  const next = addMonths(ymOf(todayAlmaty()), 1);
  const iso = isoOf(next.y, next.m, 15);
  await fireEvent.press(screen.getByTestId('cost-date'));
  await fireEvent.press(screen.getByRole('button', { name: 'Следующий месяц' }));
  await fireEvent.press(screen.getByRole('button', { name: formatLongDate(iso) }));
  expect(await screen.findByTestId('cost-future-warning')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledWith(expect.objectContaining({ effective_from: iso })));
});
