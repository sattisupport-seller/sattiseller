// Какие способы входа есть на этом телефоне (Б-7). Ключ Google нужен именно для своей платформы:
// с ключом только для iPhone хук Google на Android выбрасывает ошибку и роняет экран входа.
export type LoginOs = 'ios' | 'android' | 'web' | string;

export interface GoogleIds {
  ios?: string;
  android?: string;
  web?: string;
}

export function googleIdForPlatform(os: LoginOs, ids: GoogleIds): string | undefined {
  if (os === 'ios') return ids.ios || undefined;
  if (os === 'android') return ids.android || undefined;
  return ids.web || undefined;
}

export interface LoginMethods {
  apple: boolean;
  google: boolean;
  email: boolean;
  /** Ни одного способа войти: показываем понятное сообщение вместо пустого экрана. */
  none: boolean;
}

export function loginMethods(os: LoginOs, ids: GoogleIds, appleAvailable: boolean, emailLogin: boolean): LoginMethods {
  const apple = os === 'ios' && appleAvailable;
  const google = Boolean(googleIdForPlatform(os, ids));
  return { apple, google, email: emailLogin, none: !apple && !google && !emailLogin };
}
