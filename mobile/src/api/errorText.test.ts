import { ApiError } from '@/api/client';
import { ru } from '@/i18n/ru';

import { apiErrorText, isRetryable } from './errorText';

// Простой t: ключ «a.b» → строка из ru
const t = ((key: string) => key.split('.').reduce((o: any, k) => o?.[k], ru)) as never;

describe('apiErrorText (Б-7: текст по причине)', () => {
  test('нет сети — русский текст без технических подробностей, можно повторить', () => {
    const e = new ApiError(0, 'network', 'TypeError: fetch failed: java.net.ConnectException');
    expect(apiErrorText(e, t)).toMatch(/^Нет связи с сервером/);
    expect(isRetryable(e)).toBe(true);
  });
  test('сервер упал — «не отвечает», можно повторить', () => {
    const e = new ApiError(503, 'http', 'HTTP 503');
    expect(apiErrorText(e, t)).toMatch(/Сервер сейчас не отвечает/);
    expect(isRetryable(e)).toBe(true);
  });
  test('отказ с текстом — текст сервера, повтор не предлагается', () => {
    const e = new ApiError(422, 'validation', 'Неверная сумма');
    expect(apiErrorText(e, t)).toBe('Неверная сумма');
    expect(isRetryable(e)).toBe(false);
  });
  test('«HTTP 400» не показываем', () => {
    expect(apiErrorText(new ApiError(400, 'http', 'HTTP 400'), t)).toBe(ru.common.unknownError);
  });
  test('не ошибка API — общая фраза', () => {
    expect(apiErrorText(new Error('boom'), t)).toBe(ru.common.unknownError);
  });
});
