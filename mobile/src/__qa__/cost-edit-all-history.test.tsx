// К-38 (владелец 7.12): изменение затрат у товара, где они уже есть, — поля с текущими цифрами,
// по умолчанию «Ко всей истории», чтобы «Экономика одной продажи» сразу пересчиталась.
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const mockSave = jest.fn(async (..._a: unknown[]) => ({ id: 'v2' }));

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
    useProduct: () => m.hookResult({ data: {
      product: { product_id: 'p1', sku: 'D007', name: 'Термокружка', sold_qty: 12 },
      current_cost: { purchase_minor: 170000, delivery_to_warehouse_minor: 20050, packaging_minor: 0, other_minor: 0, effective_from: null, source: 'manual' },
    } }),
    useCostVersions: () => m.hookResult({ data: { items: [{ id: 'v1' }] } }),
    useSaveCost: () => m.hookResult({ mutateAsync: mockSave }),
    useCancelCost: () => m.hookResult({ mutate: jest.fn() }),
    useMissingCosts: () => m.hookResult({ data: { items: [] } }),
  });
});

const CostScreen = require('@/app/product/cost/[id]').default;

function renderScreen() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><CostScreen /></QueryClientProvider>);
}

beforeEach(() => mockSave.mockClear());

test('поля — текущие затраты; добавленные расходы уходят ко всей истории', async () => {
  await renderScreen();
  expect(screen.getByLabelText('Закупка').props.value).toBe('1700');
  expect(screen.getByLabelText('Доставка до склада').props.value).toBe('200.5');
  expect(screen.getByRole('radio', { name: 'Ко всей истории' }).props.accessibilityState).toEqual({ selected: true });
  expect(screen.getByText('Пересчитается прибыль 12 продаж')).toBeTruthy();
  await fireEvent.changeText(screen.getByLabelText('Упаковка'), '300');
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledWith({
    purchase: '1700',
    delivery_to_warehouse: '200.5',
    packaging: '300',
    other: '0',
    marketing: '0',
    apply_to_history: true,
    effective_from: null,
    stock_qty: null,
  }));
});

test('«С сегодняшнего дня» честно предупреждает, что прошлые продажи не изменятся', async () => {
  await renderScreen();
  await fireEvent.press(screen.getByRole('radio', { name: 'С сегодняшнего дня' }));
  expect(screen.getByText(/Прошлые продажи и «Экономика одной продажи» не изменятся/)).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(mockSave).toHaveBeenCalledWith(expect.objectContaining({ apply_to_history: false })));
});
