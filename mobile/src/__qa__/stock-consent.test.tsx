// 22.11: тесты экрана «Склад» (инвентаризация 0, приход только больше нуля) и экрана согласия на ИИ (Apple 5.1.2(i)).
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import AssistantScreen from '@/app/(tabs)/assistant';
import StockScreen from '@/app/stock';

const mockInventory = jest.fn(async () => undefined);
const mockBuffer = jest.fn(async (..._a: unknown[]) => undefined);
const mockReceipt = jest.fn(async () => undefined);
const mockConsent = jest.fn(async () => undefined);

const mockAskAsync = jest.fn(async (..._a: unknown[]) => { throw new Error("offline"); });
jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()) }));

jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), back: jest.fn(), replace: jest.fn() }),
  useLocalSearchParams: () => ({}),
  Stack: { Screen: () => null },
}));

jest.mock('@/session/SessionProvider', () => ({
  useSession: () => ({ shopId: 'shop-1', isDemo: true, locale: 'ru' }),
}));

jest.mock('@/components/ui/Overlays', () => ({
  ...jest.requireActual('@/components/ui/Overlays'),
  useToast: () => ({ show: jest.fn() }),
}));

jest.mock('@/api/hooks', () => {
  const noop = () => ({ data: undefined, isPending: false, mutate: jest.fn(), mutateAsync: jest.fn() });
  return {
    useStockList: () => ({
      data: { items: [{ productId: 'p1', sku: 'D007', name: 'Термокружка', current: 2, baseQty: 2, soldSince: 0,
        returnedSince: 0, avgDaily: 0.5, daysLeft: 4, level: 't3', delisted: false }] },
    }),
    useShops: () => ({ data: { items: [] } }),  // К-33 А3: экран склада читает режим презентации
    useStockAlerts: () => ({ data: { items: [], endingSoon: [] } }),
    useProducts: () => ({ data: { pages: [{ items: [{ product_id: 'p1', sku: 'D007', name: 'Термокружка' }] }] } }),
    useStockMutations: () => ({
      inventory: { mutateAsync: mockInventory, isPending: false },
      receipt: { mutateAsync: mockReceipt, isPending: false },
      delist: { mutateAsync: jest.fn(), isPending: false },
      relist: { mutate: jest.fn(), isPending: false },
      buffer: { mutateAsync: mockBuffer, isPending: false },
    }),
    useAIQuota: () => ({ data: { remaining: 20, limit: 30, consent_active: false, consent_version: null } }),
    useAIConsent: () => ({ mutateAsync: mockConsent, isPending: false }),
    useAsk: () => ({ mutateAsync: mockAskAsync, isPending: false }),
    useFeedback: () => ({ mutate: jest.fn() }),
    useConversations: () => ({ data: { items: [] } }),
    useDeleteConversation: noop,
    useAppConfig: () => ({ data: {} }),
  };
});

beforeEach(() => {
  mockInventory.mockClear();
  mockReceipt.mockClear();
  mockConsent.mockClear();
});

describe('склад: ввод остатка', () => {
  test('инвентаризация принимает 0 (товар закончился)', async () => {
    await render(<StockScreen />);
    await fireEvent.press(screen.getByRole('button', { name: 'Инвентаризация' }));
    await fireEvent.changeText(await screen.findByLabelText('Количество, шт.'), '0');
    await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
    await waitFor(() => expect(mockInventory).toHaveBeenCalledWith({ productId: 'p1', qty: 0 }));
  });

  test('приход принимает только больше нуля', async () => {
    await render(<StockScreen />);
    await fireEvent.press(screen.getByRole('button', { name: 'Приход' }));
    await fireEvent.changeText(await screen.findByLabelText('Количество, шт.'), '0');
    await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
    expect(mockReceipt).not.toHaveBeenCalled();
    expect(await screen.findByText('Целое число больше нуля')).toBeTruthy();
  });

  test('Б-7: буфер не меньше остатка — мягкое предупреждение, сохранить можно', async () => {
    await render(<StockScreen />);
    await fireEvent.press(screen.getByRole('button', { name: 'Буфер' }));
    await fireEvent.changeText(await screen.findByLabelText('Буфер, шт.'), '1');
    expect(screen.queryByTestId('stock-buffer-warning')).toBeNull();
    await fireEvent.changeText(screen.getByLabelText('Буфер, шт.'), '5');
    expect(await screen.findByText(/Буфер не меньше остатка \(2 шт\.\)/)).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Сохранить' }));
    await waitFor(() => expect(mockBuffer).toHaveBeenCalledWith({ productId: 'p1', buffer: 5 }));
  });
});

describe('К-24: отдельного согласия на ИИ нет (экран помощника)', () => {
  test('первый вопрос уходит сразу, без экрана согласия', async () => {
    await render(<AssistantScreen />);
    await fireEvent.changeText(await screen.findByLabelText('Спросите о магазине…'), 'Сколько прибыли за неделю?');
    await fireEvent.press(screen.getByRole('button', { name: 'Применить' }));
    await waitFor(() => expect(mockAskAsync).toHaveBeenCalled());
    expect(screen.queryByText('Помощник использует ИИ')).toBeNull();
    expect(mockConsent).not.toHaveBeenCalled();
  });

  test('Б-7: «Повторить» после сбоя не дублирует вопрос в ленте', async () => {
    mockAskAsync.mockClear();
    await render(<AssistantScreen />);
    await fireEvent.changeText(await screen.findByLabelText('Спросите о магазине…'), 'Сколько заказов было вчера без отмен?');
    await fireEvent.press(screen.getByRole('button', { name: 'Применить' }));
    await screen.findByText('Не удалось получить ответ');
    await fireEvent.press(screen.getByRole('button', { name: 'Повторить' }));
    await waitFor(() => expect(mockAskAsync).toHaveBeenCalledTimes(2));
    expect(screen.getAllByText('Сколько заказов было вчера без отмен?')).toHaveLength(1);
  });
});
