import * as Clipboard from 'expo-clipboard';
import { useState } from 'react';
import { KeyboardAvoidingView, ScrollView, View } from 'react-native';

import { ApiError } from '@/api/client';
import { useFeedback, useReplyDraft } from '@/api/hooks';
import { draftErrorText } from '@/api/aiErrors';
import type { ReplyDraft } from '@/api/types';
import { Button } from '@/components/ui/Button';
import { TextField } from '@/components/ui/Inputs';
import { Txt } from '@/components/ui/Text';
import { Banner, Card, Chip } from '@/components/ui/Surfaces';
import { useToast, contentColumn, KEYBOARD_BEHAVIOR } from '@/components/ui/Overlays';
import { useSession } from '@/session/SessionProvider';
import { useI18n } from '@/i18n';
import { useTheme } from '@/theme/useTheme';
import { layout, sizes } from '@/theme/tokens';

// Ответ покупателю (docs/spec.md, 8.9): только из вставленного вопроса, приложение ничего не отправляет.
export default function ReplyDraftScreen() {
  const { t } = useI18n();
  const { colors, spacing } = useTheme();
  const toast = useToast();
  const { shopId } = useSession();
  const reply = useReplyDraft(shopId);
  const feedback = useFeedback();
  const [flagged, setFlagged] = useState(false);
  const [question, setQuestion] = useState('');
  const [tone, setTone] = useState<'polite' | 'short'>('polite');
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ReplyDraft | null>(null);

  const make = async () => {
    setError(null);
    try {
      setResult(await reply.mutateAsync({ question, tone }));
      setFlagged(false);
    } catch (e) {
      setError(draftErrorText(e, t));
    }
  };

  const copy = async (text: string) => {
    await Clipboard.setStringAsync(text);
    toast.show(t('common.copied'));
  };

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={KEYBOARD_BEHAVIOR}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={KEYBOARD_BEHAVIOR}>
        <ScrollView contentContainerStyle={{ ...contentColumn, paddingTop: spacing.lg, paddingBottom: layout.contentBottom, gap: spacing.md }} style={{ backgroundColor: colors.bg }} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
          <TextField
            label={t('assistant.replyQuestion')}
            value={question}
            onChangeText={(v) => { setQuestion(v); setError(null); }}
            placeholder={t('assistant.replyPaste')}
            multiline
            minHeight={sizes.textArea}
            maxLength={500}
            hint={t('assistant.replyWarning')}
          />
          <Txt variant="subheadMedium" tone="secondary">{t('assistant.replyTone')}</Txt>
          <View style={{ flexDirection: 'row' }}>
            <Chip label={t('assistant.tonePolite')} selected={tone === 'polite'} onPress={() => setTone('polite')} />
            <Chip label={t('assistant.toneShort')} selected={tone === 'short'} onPress={() => setTone('short')} />
          </View>
          {error ? <Banner text={error} tone="danger" /> : null}
          <Button title={t('assistant.makeReply')} onPress={make} loading={reply.isPending} disabled={!question.trim()} fullWidth />

          {result ? (
            <>
              <Card style={{ gap: spacing.md }}>
                <Txt variant="footnoteStrong" tone="secondary">{t('assistant.reply')}</Txt>
                <Txt variant="body" selectable>{result.reply}</Txt>
                <Button title={t('common.copy')} size="S" variant="secondary" onPress={() => copy(result.reply)} />
              </Card>
              {result.warnings.map((w) => <Banner key={w} text={w} tone="warning" />)}
              <Txt variant="footnote" tone="tertiary">{t('assistant.replySendYourself')}</Txt>
              {/* Google Play: жалоба на созданный ИИ текст — прямо в приложении */}
              <Button
                title={flagged ? t('assistant.flagSent') : t('assistant.flagDraft')}
                variant="text"
                disabled={flagged || !shopId}
                onPress={() => {
                  if (!shopId) return;
                  feedback.mutate({ shop_id: shopId, turn_id: null, kind: 'flag', reason: 'reply_draft' });
                  setFlagged(true);
                  toast.show(t('assistant.flagSent'));
                }}
                fullWidth
              />
            </>
          ) : null}
        </ScrollView>
      </KeyboardAvoidingView>
    </KeyboardAvoidingView>
  );
}
