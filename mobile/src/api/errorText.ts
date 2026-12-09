// Б-7: текст ошибки сохранения в формах — по причине, по-русски/по-казахски, без технических подробностей.
// Нет сети → «Нет связи с сервером…» и кнопка «Повторить»; сервер не ответил → то же с повтором;
// сервер отклонил данные (4xx) → его текст (он уже на языке пользователя и говорит, что исправить).
import { ApiError } from '@/api/client';
import type { useI18n } from '@/i18n';

type T = ReturnType<typeof useI18n>['t'];

/** Сбой связи или сервера: повтор того же запроса может пройти. */
export function isRetryable(e: unknown): boolean {
  if (!(e instanceof ApiError)) return false;
  return e.code === 'network' || e.status === 0 || e.status >= 500 || e.status === 429;
}

export function apiErrorText(e: unknown, t: T): string {
  if (e instanceof ApiError) {
    if (e.code === 'network' || e.status === 0) return t('common.saveNetworkError');
    if (e.status === 429) return t('common.tooManyRequests');
    if (e.status >= 500) return t('common.serverError');
    // Текст сервера показываем, только если это фраза для человека, а не «HTTP 400»
    if (e.message && !/^HTTP \d+$/.test(e.message)) return e.message;
  }
  return t('common.unknownError');
}
