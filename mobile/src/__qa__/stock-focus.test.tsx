// Б-7 (N7): «Остаток товара» из карточки открывает склад на этом товаре; «Все товары» — общий список.
import { fireEvent, render, screen } from '@testing-library/react-native';

const mockUseProducts = jest.fn((..._a: unknown[]) => ({
  data: { pages: [{ items: [
    { product_id: 'p1', sku: 'D007', name: 'Термокружка' },
    { product_id: 'p2', sku: 'D008', name: 'Бутылка' },
  ] }] },
}));

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()) }));
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), back: jest.fn(), replace: jest.fn() }),
  useLocalSearchParams: () => ({ product: 'p1', q: 'D007' }),
  Stack: { Screen: () => null },
}));
jest.mock('@/session/SessionProvider', () => ({ useSession: () => ({ shopId: 'shop-1', isDemo: false, locale: 'ru' }) }));
jest.mock('@/components/ui/Overlays', () => ({ ...jest.requireActual('@/components/ui/Overlays'), useToast: () => ({ show: jest.fn() }) }));
jest.mock('@/api/hooks', () => ({
  useStockList: () => ({ data: { items: [] } }),
  useShops: () => ({ data: { items: [] } }),
  useStockAlerts: () => ({ data: { items: [], endingSoon: [] } }),
  useProducts: (...a: unknown[]) => mockUseProducts(...a),
  useStockMutations: () => ({
    inventory: { mutateAsync: jest.fn(), isPending: false },
    receipt: { mutateAsync: jest.fn(), isPending: false },
    delist: { mutateAsync: jest.fn(), isPending: false },
    relist: { mutate: jest.fn(), isPending: false },
    buffer: { mutateAsync: jest.fn(), isPending: false },
  }),
}));

const StockScreen = require('@/app/stock').default;

test('открыт на товаре из карточки: ищем по артикулу, показываем только его', async () => {
  await render(<StockScreen />);
  expect(mockUseProducts).toHaveBeenLastCalledWith('shop-1', '30d', null, 'profit_desc', 'D007');
  expect(screen.getByText('Термокружка')).toBeTruthy();
  expect(screen.queryByText('Бутылка')).toBeNull();
  await fireEvent.press(screen.getByRole('button', { name: 'Все товары' }));
  expect(mockUseProducts).toHaveBeenLastCalledWith('shop-1', '30d', null, 'profit_desc', '');
  expect(screen.getByText('Бутылка')).toBeTruthy();
});
