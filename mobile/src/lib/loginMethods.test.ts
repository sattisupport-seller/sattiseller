import { googleIdForPlatform, loginMethods } from './loginMethods';

describe('loginMethods (Б-7: вход на Android)', () => {
  test('без ключей и без почты на Android нет ни одного способа', () => {
    expect(loginMethods('android', {}, false, false)).toEqual({ apple: false, google: false, email: false, none: true });
  });

  test('ключ Google только для iPhone не включает Google на Android', () => {
    expect(googleIdForPlatform('android', { ios: 'ios-id' })).toBeUndefined();
    expect(loginMethods('android', { ios: 'ios-id' }, false, false).none).toBe(true);
    expect(loginMethods('ios', { ios: 'ios-id' }, false, false).google).toBe(true);
  });

  test('Apple только на iPhone и только если доступен', () => {
    expect(loginMethods('ios', {}, true, false)).toMatchObject({ apple: true, none: false });
    expect(loginMethods('android', {}, true, false).apple).toBe(false);
  });

  test('вход по почте даёт способ войти на любой платформе', () => {
    expect(loginMethods('android', {}, false, true)).toMatchObject({ email: true, none: false });
  });

  test('ключ Android включает Google на Android', () => {
    expect(loginMethods('android', { android: 'a-id' }, false, false)).toMatchObject({ google: true, none: false });
  });
});
