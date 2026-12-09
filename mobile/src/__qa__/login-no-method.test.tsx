// Б-7: без единого способа входа экран объясняет, что вход не настроен, а не остаётся пустым.
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

// Б-7: сборка без ключей Google и без входа по почте
delete process.env.EXPO_PUBLIC_EMAIL_LOGIN;
delete process.env.EXPO_PUBLIC_GOOGLE_CLIENT_ID_IOS;
delete process.env.EXPO_PUBLIC_GOOGLE_CLIENT_ID_ANDROID;
delete process.env.EXPO_PUBLIC_GOOGLE_CLIENT_ID_WEB;

const mockPush = jest.fn();
const mockRequestCode = jest.fn(async () => undefined);

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()) }));
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: mockPush, back: jest.fn(), replace: jest.fn() }),
  useLocalSearchParams: () => ({}),
  Stack: { Screen: () => null },
  Link: ({ children }: { children: React.ReactNode }) => children,
}));
jest.mock('expo-web-browser', () => ({ openBrowserAsync: jest.fn(), maybeCompleteAuthSession: jest.fn() }));
jest.mock('expo-linking', () => ({ openURL: jest.fn(), createURL: (p: string) => p }));
jest.mock('@/session/SessionProvider', () => ({
  useSession: () => ({ shopId: null, isDemo: false, locale: 'ru', requestCode: mockRequestCode, signInWithIdToken: jest.fn(), acceptTerms: jest.fn() }),
}));
jest.mock('@/api/hooks', () => require('./screenMocks').hooksMock({
  useAppConfig: () => require('./screenMocks').hookResult({ data: { privacy_url: 'https://example.invalid/p', terms_url: 'https://example.invalid/t' } }),
}));

const LoginScreen = require('@/app/login').default;

function renderLogin() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><LoginScreen /></QueryClientProvider>);
}

test('без способов входа — понятное сообщение, а не пустой экран', async () => {
  await renderLogin();
  expect(screen.getByTestId('login-no-method')).toBeTruthy();
  expect(screen.getByText('Вход пока недоступен')).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Получить код' })).toBeNull();
});
