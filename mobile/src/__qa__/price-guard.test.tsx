// Этап 2: «Я плательщик НДС», минимальная цена без убытка, порог доставки, буфер и остаток — карточка товара и
// калькулятор затрат берут одни и те же цифры сервера (product.price_guard = то же, что «Обзор» /money).
import { fireEvent, render, screen } from '@testing-library/react-native';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

let mockGuard: Record<string, unknown> | null = null;
const mockParams: Record<string, string> = { id: 'p1' };

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()) }));
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), back: jest.fn(), replace: jest.fn() }),
  useLocalSearchParams: () => mockParams,
  Stack: { Screen: () => null },
}));
jest.mock('@/components/ui/Overlays', () => ({ ...jest.requireActual('@/components/ui/Overlays'), useToast: () => ({ show: jest.fn() }) }));
jest.mock('@/session/SessionProvider', () => ({ useSession: () => ({ shopId: 'shop-1', isDemo: false, locale: 'ru' }) }));
jest.mock('@/api/hooks', () => {
  const m = require('./screenMocks');
  const base = require('./fixtures/productDetail.json');
  return m.hooksMock({
    useProduct: () => m.hookResult({ data: {
      ...base,
      economics: { avg_price_minor: 500000, landed_minor: 300000, purchase_delivery_minor: 300000, packaging_minor: 0,
        other_cost_minor: 0, marketing_minor: 0, ads_minor: 0, commission_bp: 1250, commission_minor: 62500,
        delivery_minor: 0, tax_minor: 15000, profit_per_unit_minor: 122500 },
      current_cost: { purchase_minor: 300000, delivery_to_warehouse_minor: 0, packaging_minor: 0, other_minor: 0,
        marketing_minor: 0, effective_from: null, source: 'manual' },
      price_guard: mockGuard,
    } }),
    useCostVersions: () => m.hookResult({ data: { items: [{ id: 'v1' }] } }),
    useSaveCost: () => m.hookResult({ mutateAsync: jest.fn() }),
    useCancelCost: () => m.hookResult({ mutate: jest.fn() }),
    useMissingCosts: () => m.hookResult({ data: { items: [] } }),
  });
});

const ProductScreen = require('@/app/product/[id]').default;
const CostScreen = require('@/app/product/cost/[id]').default;

function show(C: React.ComponentType) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><C /></QueryClientProvider>);
}

const guard = (over: Record<string, unknown> = {}) => ({
  period: { from: '2026-11-10', to: '2026-12-09' }, vat_payer: false, avg_price_minor: 500000,
  min_price_minor: 410000, worst_rate_bp: 1300,
  threshold_hint: { threshold_tenge: 5000, suggested_price_minor: 499000, gain_per_order_minor: 40000 },
  stock: { current: 4, buffer: 2, for_sale: 2, level: 't5', delisted: false, example: false }, ...over,
});

beforeEach(() => { mockGuard = guard(); mockParams.from = ''; });

test('карточка: минимальная цена, порог, НДС, остаток с буфером и уведомление 10/5/3', async () => {
  await show(ProductScreen);
  expect(screen.getByText('Цена и остаток')).toBeTruthy();
  expect(screen.getByText('Расчёт без НДС-зачёта: комиссия и доставка Kaspi — с НДС')).toBeTruthy();
  expect(screen.getByText('Минимальная цена без убытка')).toBeTruthy();
  expect(screen.getByText(/4\s100\s₸/)).toBeTruthy();
  expect(screen.getByText(/порога доставки 5\s000\s₸/)).toBeTruthy();
  expect(screen.getByText('Буфер автоснятия')).toBeTruthy();
  expect(screen.getByText('Видно в Kaspi')).toBeTruthy();
  expect(screen.getByText('Мало на складе — уведомления при 10, 5 и 3 шт.')).toBeTruthy();
  expect(screen.queryByText(/продаётся в убыток/)).toBeNull();
});

test('карточка: плательщик НДС, цена ниже минимальной, товар закончился', async () => {
  mockGuard = guard({ vat_payer: true, avg_price_minor: 400000, min_price_minor: 430000, threshold_hint: null,
    stock: { current: 0, buffer: 0, for_sale: 0, level: 'out', delisted: true } });
  await show(ProductScreen);
  expect(screen.getByText('Расчёт как для плательщика НДС: выручка, комиссия и доставка — без НДС')).toBeTruthy();
  expect(screen.getByText('Средняя цена ниже минимальной — товар продаётся в убыток')).toBeTruthy();
  expect(screen.getByText('Закончился — уведомление отправлено')).toBeTruthy();
  expect(screen.queryByText(/порога доставки/)).toBeNull();
});

test('карточка: без продаж и без остатка — подсказки вместо нулей', async () => {
  mockGuard = guard({ min_price_minor: null, avg_price_minor: null, threshold_hint: null, stock: null });
  await show(ProductScreen);
  expect(screen.getByText('Появится после продаж с указанными затратами')).toBeTruthy();
  expect(screen.getByText('Остаток не внесён')).toBeTruthy();
});

test('калькулятор: та же минимальная цена и режим НДС, предупреждение об убытке при вводе', async () => {
  mockParams.from = 'economy';
  await show(CostScreen);
  expect(screen.getByTestId('cost-min-price').props.children).toMatch(/4\s100\s₸/);
  expect(screen.getByText('Считаем без НДС-зачёта')).toBeTruthy();
  expect(screen.queryByText(/в убыток/)).toBeNull();
  await fireEvent.changeText(screen.getByLabelText('Закупка'), '5000');
  expect(screen.getByText('С новыми затратами продажа по средней цене — в убыток')).toBeTruthy();
});
