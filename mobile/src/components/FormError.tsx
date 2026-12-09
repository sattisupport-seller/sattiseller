// Б-7: ошибка отправки формы — текст и, если это сбой связи или сервера, кнопка «Повторить».
import { useState } from 'react';
import { View } from 'react-native';

import { apiErrorText, isRetryable } from '@/api/errorText';

import { Button } from '@/components/ui/Button';
import { Txt } from '@/components/ui/Text';
import { useI18n } from '@/i18n';
import { useTheme } from '@/theme/useTheme';

export function FormError({ text, onRetry, testID }: { text: string | null; onRetry?: (() => void) | null; testID?: string }) {
  const { t } = useI18n();
  const { spacing } = useTheme();
  if (!text) return null;
  return (
    <View style={{ gap: spacing.sm }} testID={testID}>
      <Txt variant="footnote" tone="danger" accessibilityLiveRegion="polite" accessibilityRole="alert">{text}</Txt>
      {onRetry ? <Button title={t('common.retry')} onPress={onRetry} variant="secondary" size="M" /> : null}
    </View>
  );
}

/** Состояние ошибки отправки: fail(e) — текст по причине и признак «можно повторить», clear() — сброс. */
export function useSendError() {
  const { t } = useI18n();
  const [sendError, setSendError] = useState<{ text: string; retry: boolean } | null>(null);
  return {
    sendError,
    fail: (e: unknown) => setSendError({ text: apiErrorText(e, t), retry: isRetryable(e) }),
    clear: () => setSendError(null),
  };
}
