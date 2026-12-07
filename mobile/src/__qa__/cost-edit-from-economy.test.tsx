// К-38 (владелец 7.12): «Изменить» у «Экономики одной продажи» открывает форму с цифрами из этого блока,
// а не с последней записью затрат (экономика — средняя по продажам периода).
import { render, screen } from '@testing-library/react-native';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()) }));
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), back: jest.fn(), replace: jest.fn() }),
  useLocalSearchParams: () => ({ id: 'p1', from: 'economy', period: '30d' }),
  Stack: { Screen: () => null },
}));
jest.mock('@/components/ui/Overlays', () => ({ ...jest.requireActual('@/components/ui/Overlays'), useToast: () => ({ show: jest.fn() }) }));
jest.mock('@/session/SessionProvider', () => ({ useSession: () => ({ shopId: 'shop-1', isDemo: false, locale: 'ru' }) }));
jest.mock('@/api/hooks', () => {
  const m = require('./screenMocks');
  return m.hooksMock({
    useProduct: () => m.hookResult({ data: {
      product: { product_id: 'p1', sku: '908017688', name: 'TOOLNEX', sold_qty: 101 },
      current_cost: { purchase_minor: 7441200, delivery_to_warehouse_minor: 0, packaging_minor: 135000, other_minor: 1199900, effective_from: '2026-11-30', source: 'вручную' },
      economics: { avg_price_minor: 13843500, landed_minor: 8076500, purchase_delivery_minor: 7620700, packaging_minor: 135000, other_cost_minor: 320800,
        commission_bp: 1290, commission_minor: 1788000, delivery_minor: 224200, tax_minor: 415300, profit_per_unit_minor: 3339600 },
    } }),
    useCostVersions: () => m.hookResult({ data: { items: [{ id: 'v1' }, { id: 'v2' }] } }),
    useSaveCost: () => m.hookResult({ mutateAsync: jest.fn() }),
    useCancelCost: () => m.hookResult({ mutate: jest.fn() }),
    useMissingCosts: () => m.hookResult({ data: { items: [] } }),
  });
});

const CostScreen = require('@/app/product/cost/[id]').default;

test('поля — те же цифры, что в «Экономике одной продажи»', async () => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await render(<QueryClientProvider client={qc}><CostScreen /></QueryClientProvider>);
  expect(screen.getByLabelText('Закупка').props.value).toBe('76207');
  expect(screen.getByLabelText('Доставка до склада').props.value).toBe('0');
  expect(screen.getByLabelText('Упаковка').props.value).toBe('1350');
  expect(screen.getByLabelText('Прочее').props.value).toBe('3208');
});

test('все строки экономики видны, прибыль с продажи пересчитывается при вводе', async () => {
  const { fireEvent } = require('@testing-library/react-native');
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await render(<QueryClientProvider client={qc}><CostScreen /></QueryClientProvider>);
  for (const label of ['Средняя цена', 'Комиссия 12,9%', 'Доставка покупателю', 'Налог', 'Чистая прибыль с продажи', 'Маркетинг']) {
    expect(screen.getByText(label)).toBeTruthy();
  }
  // 138 435 − (76 207 + 0 + 1 350 + 3 208) − 17 880 − 2 242 − 4 153 = 33 395
  expect(screen.getByText(/\+33.395/)).toBeTruthy();
  await fireEvent.changeText(screen.getByLabelText('Прочее'), '13208');
  expect(screen.getByText(/\+23.395/)).toBeTruthy();
  // маркетинг 5 000 на единицу — чистая прибыль с продажи меньше на 5 000
  await fireEvent.changeText(screen.getByLabelText('Маркетинг'), '5000');
  expect(screen.getByText(/\+18.395/)).toBeTruthy();
});
