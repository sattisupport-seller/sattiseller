import { useRouter } from 'expo-router';
import { CircleAlert, FileText, Flag, History, MessageCircle, Send, Sparkles, SquarePen, ThumbsDown, ThumbsUp } from 'lucide-react-native';
import { useRef, useState, type ReactNode } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, TextInput, View, type ScrollViewInstance } from 'react-native';

import { ApiError, request } from '@/api/client';
import {
  useAIQuota, useAsk, useConversations, useDeleteConversation, useFeedback,
} from '@/api/hooks';
import type { AskAnswer } from '@/api/types';
import { Button } from '@/components/ui/Button';
import { TabHeader } from '@/components/ui/Header';
import { IconButton } from '@/components/ui/IconButton';
import { Badge, Banner, Chip, GroupCard, ListRow, Section, type Tone } from '@/components/ui/Surfaces';
import { Txt } from '@/components/ui/Text';
import { contentColumn, KEYBOARD_BEHAVIOR, Sheet, useToast } from '@/components/ui/Overlays';
import { useSession } from '@/session/SessionProvider';
import { useI18n } from '@/i18n';
import { useTheme } from '@/theme/useTheme';
import { formatTimeAlmaty } from '@/lib/format';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { iconSize, hitSlop as slop, spacing as sp, radii as radiiT, sizes, typography } from '@/theme/tokens';

type Msg =
  | { id: string; role: 'user'; text: string }
  | { id: string; role: 'assistant'; answer: AskAnswer };

const EXAMPLES = [
  'Почему упала прибыль за последние 14 дней?',
  'Какие товары в минус?',
  'Для каких товаров не заполнена закупка?',
  'Сколько заказов вчера?',
];

// Помощник (docs/design.md, 12.13): ответы с основаниями, согласие перед первым вопросом, жалоба на ответ.
export default function AssistantScreen() {
  const insets = useSafeAreaInsets();  // К-35 п.5: шапка не под строкой состояния и «островком»
  const { t } = useI18n();
  const { colors, spacing, radii } = useTheme();
  const router = useRouter();
  const toast = useToast();
  const { shopId, isDemo } = useSession();
  const quota = useAIQuota(shopId);
  const ask = useAsk(shopId);
  const feedback = useFeedback();
  const conversations = useConversations(shopId);
  const deleteConv = useDeleteConversation(shopId);

  const [messages, setMessages] = useState<Msg[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [input, setInput] = useState('');
  const [historyOpen, setHistoryOpen] = useState(false);
  const [flagTurn, setFlagTurn] = useState<string | null>(null);
  const [limitHit, setLimitHit] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [lastQuestion, setLastQuestion] = useState<string | null>(null);
  const scrollRef = useRef<ScrollViewInstance>(null);

  const hasChat = messages.length > 0;
  const remaining = quota.data?.remaining ?? quota.data?.limit ?? 20;

  // К-24: отдельного согласия на ИИ нет — оно входит в галочку условий при регистрации.
  const send = async (question: string) => {
    const q = question.trim();
    if (!q) return;
    setFailed(null);
    setLimitHit(false);
    setLastQuestion(q);
    setInput('');
    // Б-7: «Повторить» после сбоя — тот же вопрос без ответа уже в ленте, второй пузырь не добавляем
    setMessages((m) => {
      const last = m[m.length - 1];
      if (last?.role === 'user' && last.text === q) return m;
      return [...m, { id: `u-${Date.now()}`, role: 'user', text: q }];
    });
    try {
      const res = await ask.mutateAsync({ question: q, conversationId });
      setConversationId(res.conversationId);
      setMessages((m) => [...m, { id: res.turnId, role: 'assistant', answer: res }]);
      setTimeout(() => scrollRef.current?.scrollToEnd({ animated: true }), 120);
    } catch (e) {
      if (e instanceof ApiError && e.status === 429) setLimitHit(true);
      else setFailed(e instanceof ApiError && e.status === 403 ? e.message : t('assistant.failed'));
    }
  };

  const giveFeedback = (turnId: string, kind: 'up' | 'down' | 'flag', reason?: string) => {
    if (!shopId) return;
    feedback.mutate({ shop_id: shopId, turn_id: turnId, kind, reason });
    if (kind === 'flag') toast.show(t('assistant.flagSent'));
  };

  const startNew = () => {
    setMessages([]);
    setConversationId(null);
    setLimitHit(false);
    setFailed(null);
  };

  const openConversation = async (id: string) => {
    setHistoryOpen(false);
    const conv = await request<{ id: string; turns: { id: string; question: string; answer: AskAnswer }[] }>(
      `/ai/conversations/${id}`,
    );
    setConversationId(id);
    setMessages(conv.turns.flatMap((turn) => [
      { id: `${turn.id}-q`, role: 'user' as const, text: turn.question },
      { id: turn.id, role: 'assistant' as const, answer: turn.answer },
    ]));
  };

  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: colors.bg, paddingTop: insets.top }} behavior={KEYBOARD_BEHAVIOR} keyboardVerticalOffset={0}>{/* К-36: на вкладке без шапки смещение не нужно — 90 давало пустую полосу над клавиатурой */}
      <ScrollView
        ref={scrollRef}
        contentContainerStyle={{ ...contentColumn, paddingBottom: spacing.lg }}
        keyboardShouldPersistTaps="handled"
      >
        <TabHeader
          title={t('assistant.title')}
          subtitle={<Txt variant="subhead" tone="tertiary">{isDemo ? t('assistant.demoNote') : t('assistant.subtitle')}</Txt>}  /* К-35 п.7: одна строка по режиму */
          right={
            <>
              <IconButton label={t('assistant.history')} onPress={() => setHistoryOpen(true)}>
                <History size={iconSize.lg} color={colors.textSecondary} />
              </IconButton>
              <IconButton label={t('assistant.newDialog')} onPress={startNew}>
                <SquarePen size={iconSize.lg} color={colors.textSecondary} />
              </IconButton>
            </>
          }
        />


        {!hasChat ? (
          <>
            <View style={{ gap: spacing.md, marginTop: spacing.md }}>
              <ActionCard icon={<Sparkles size={iconSize.lg} color={colors.onPrimarySoft} />} title={t('assistant.cardAsk')} onPress={() => setInput('')} />
              <ActionCard icon={<FileText size={iconSize.lg} color={colors.onPrimarySoft} />} title={t('assistant.cardProduct')} onPress={() => router.push('/assistant/product-draft')} />
              <ActionCard icon={<MessageCircle size={iconSize.lg} color={colors.onPrimarySoft} />} title={t('assistant.cardReply')} onPress={() => router.push('/assistant/reply-draft')} />
            </View>
            <Section title={t('assistant.examples')}>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
                {EXAMPLES.map((e) => (
                  <Chip key={e} label={e} selected={false} onPress={() => send(e)} />
                ))}
              </View>
            </Section>
          </>
        ) : null}

        <View style={{ gap: spacing.md, marginTop: spacing.md }}>
          {messages.map((m) =>
            m.role === 'user' ? (
              <View
                key={m.id}
                style={{ alignSelf: 'flex-end', maxWidth: '80%', backgroundColor: colors.primaryButton, borderRadius: radiiT.xl, borderBottomRightRadius: radiiT.xs, paddingVertical: sp.md, paddingHorizontal: sp.md }}
              >
                <Txt variant="body" tone="onPrimary">{m.text}</Txt>
              </View>
            ) : (
              <AnswerCard
                key={m.id}
                answer={m.answer}
                onUp={() => giveFeedback(m.id, 'up')}
                onDown={() => giveFeedback(m.id, 'down')}
                onFlag={() => setFlagTurn(m.id)}
              />
            ),
          )}
          {ask.isPending ? (
            <View style={{ alignSelf: 'flex-start', backgroundColor: colors.surface, borderRadius: radiiT.xl, borderBottomLeftRadius: radiiT.xs, borderWidth: 1, borderColor: colors.border, padding: sp.md }}>
              <Txt variant="footnote" tone="secondary">{t('assistant.typing')}</Txt>
            </View>
          ) : null}
          {failed ? (
            <Banner
              text={failed}
              tone="danger"
              action={t('common.retry')}
              onAction={() => (lastQuestion ? send(lastQuestion) : undefined)}
            />
          ) : null}
          {limitHit ? <Banner text={t('assistant.limit')} tone="warning" action={t('assistant.openReports')} onAction={() => router.push('/(tabs)')} /> : null}
        </View>
      </ScrollView>

      <View style={{ paddingHorizontal: spacing.lg, paddingTop: spacing.sm, paddingBottom: spacing.sm, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.divider, gap: spacing.sm }}>
        {hasChat ? (
          <>
            {/* К-35 п.3: карточка и ответ покупателю — всегда под рукой, без возврата к началу чата */}
            {/* №18: одна прокручиваемая строка вместо двух кнопок столбцом и чипа — диалогу остаётся больше места на SE */}
            <ScrollView horizontal showsHorizontalScrollIndicator={false} keyboardShouldPersistTaps="handled"
              contentContainerStyle={{ gap: spacing.sm, alignItems: 'center' }}>
              <Button title={t('assistant.cardProduct')} size="S" variant="secondary" icon={<FileText size={iconSize.sm} color={colors.textPrimary} />}
                onPress={() => router.push('/assistant/product-draft')} />
              <Button title={t('assistant.cardReply')} size="S" variant="secondary" icon={<MessageCircle size={iconSize.sm} color={colors.textPrimary} />}
                onPress={() => router.push('/assistant/reply-draft')} />
              {EXAMPLES.slice(0, 3).map((e) => <Chip key={e} label={e} selected={false} onPress={() => send(e)} />)}
            </ScrollView>
          </>
        ) : null}
        <Txt variant="footnote" tone={remaining <= 5 ? 'warning' : 'tertiary'}>{t('assistant.remaining', { count: remaining })}</Txt>
        <View style={{ flexDirection: 'row', alignItems: 'flex-end', gap: spacing.sm }}>
          <View style={{ flex: 1, minHeight: sizes.touch, maxHeight: sizes.chatInputMax, backgroundColor: colors.surfaceAlt, borderRadius: radii.xl, paddingHorizontal: spacing.lg, justifyContent: 'center' }}>
            <TextInput
              accessibilityLabel={t('assistant.placeholder')}
              value={input}
              onChangeText={setInput}
              placeholder={t('assistant.placeholder')}
              placeholderTextColor={colors.textTertiary}
              multiline
              maxLength={500}
              style={{ color: colors.textPrimary, fontFamily: undefined, fontSize: typography.body.size, paddingVertical: sp.md }}
            />
          </View>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={t('common.apply')}
            disabled={!input.trim() || ask.isPending}
            onPress={() => send(input)}
            style={{ width: sizes.touch, height: sizes.touch, borderRadius: sizes.touch / 2, alignItems: 'center', justifyContent: 'center', backgroundColor: input.trim() ? colors.primaryButton : colors.surfaceAlt }}
          >
            <Send size={iconSize.md} color={input.trim() ? colors.onPrimary : colors.textDisabled} />
          </Pressable>
        </View>
      </View>


      <Sheet visible={historyOpen} onClose={() => setHistoryOpen(false)} title={t('assistant.history')}>
        {conversations.data?.items.length ? (
          <GroupCard>
            {conversations.data.items.map((c, i, arr) => (
              <ListRow
                key={c.id}
                title={c.title}
                subtitle={formatTimeAlmaty(c.created_at)}
                right={
                  <Pressable accessibilityRole="button" accessibilityLabel={t('assistant.deleteDialog')} onPress={() => deleteConv.mutate(c.id)} hitSlop={slop.md}>
                    <Txt variant="footnote" tone="danger">{t('common.delete')}</Txt>
                  </Pressable>
                }
                onPress={() => openConversation(c.id)}
                last={i === arr.length - 1}
              />
            ))}
          </GroupCard>
        ) : (
          <Txt variant="body" tone="secondary">{t('assistant.emptyHistory')}</Txt>
        )}
      </Sheet>

      <Sheet visible={!!flagTurn} onClose={() => setFlagTurn(null)} title={t('assistant.flagTitle')}>
        {[
          { key: 'wrong_numbers', label: t('assistant.flagWrong') },
          { key: 'rude', label: t('assistant.flagRude') },
          { key: 'other', label: t('assistant.flagOther') },
        ].map((r) => (
          <Button
            key={r.key}
            title={r.label}
            variant="outline"
            fullWidth
            onPress={() => {
              if (flagTurn) giveFeedback(flagTurn, 'flag', r.key);
              setFlagTurn(null);
            }}
          />
        ))}
      </Sheet>
    </KeyboardAvoidingView>
  );
}

function ActionCard({ icon, title, onPress }: { icon: ReactNode; title: string; onPress: () => void }) {
  const { colors, spacing, radii } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={title}
      onPress={onPress}
      style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md, backgroundColor: colors.surface, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.border, padding: spacing.lg }}
    >
      <View style={{ width: sizes.avatar, height: sizes.avatar, borderRadius: sizes.avatar / 2, backgroundColor: colors.primarySoft, alignItems: 'center', justifyContent: 'center' }}>{icon}</View>
      <Txt variant="headline" style={{ flex: 1 }}>{title}</Txt>
    </Pressable>
  );
}

function AnswerCard({ answer, onFlag, onUp, onDown }: { answer: AskAnswer; onFlag: () => void; onUp: () => void; onDown: () => void }) {
  const { t } = useI18n();
  const { colors, spacing, radii } = useTheme();
  const router = useRouter();
  const tone: Tone = answer.confidence === 'high' ? 'success' : answer.confidence === 'medium' ? 'warning' : 'danger';
  const level = answer.confidence === 'high' ? t('assistant.levelHigh') : answer.confidence === 'medium' ? t('assistant.levelMedium') : t('assistant.levelLow');
  const action = answer.suggestedActions[0];
  return (
    <View style={{ alignSelf: 'stretch', backgroundColor: colors.surface, borderRadius: radii.xl, borderBottomLeftRadius: radiiT.xs, borderWidth: 1, borderColor: colors.border, padding: spacing.lg, gap: spacing.md }}>
      <Txt variant="footnote" tone="secondary">{t('assistant.aiLabel')}</Txt>
      <Txt variant="body">{answer.renderedAnswer}</Txt>

      {answer.evidence.length > 0 ? (
        <View style={{ gap: sp.sm }}>
          <Txt variant="footnoteStrong" tone="secondary">{t('assistant.basis')}</Txt>
          {answer.evidence.map((e) => (
            <View key={e.factId} style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', gap: spacing.md }}>
              <Txt variant="subhead" tone="secondary" style={{ flex: 1 }}>{e.label}</Txt>
              <Txt variant="headline" numeric align="right" style={{ flexShrink: 0, maxWidth: '50%' }}>{e.text ?? String(e.value)}</Txt>
            </View>
          ))}
        </View>
      ) : null}

      {answer.missingData.length > 0 ? <Banner text={answer.missingData.join('. ')} tone="warning" /> : null}

      {answer.confidence ? (
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.sm, flexWrap: 'wrap' }}>
          <Badge label={t('assistant.confidence', { level })} tone={tone} icon={<CircleAlert size={iconSize.xs} color={colors.textSecondary} />} />
          {answer.confidenceReason ? <Txt variant="footnote" tone="tertiary">{answer.confidenceReason}</Txt> : null}
        </View>
      ) : null}

      <Txt variant="footnote" tone="tertiary">{t('assistant.dataAt', { time: formatTimeAlmaty(answer.dataAsOf) })}</Txt>

      {action ? (
        <View style={{ flexDirection: 'row' }}>
          <Button
            title={action.type === 'open_tax_settings' ? t('assistant.openTax') : t('assistant.openProduct')}
            size="S"
            variant="secondary"
            onPress={() => {
              if (action.type === 'open_tax_settings') router.push('/settings/tax');
              else if (action.entityId) router.push(`/product/${action.entityId}`);
            }}
          />
        </View>
      ) : null}

      <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md, borderTopWidth: 1, borderTopColor: colors.divider, paddingTop: spacing.md }}>
        <Txt variant="footnote" tone="tertiary" style={{ flex: 1 }}>{t('assistant.helpful')}</Txt>
        <IconButton label={t('assistant.helpfulYes')} onPress={onUp}><ThumbsUp size={iconSize.md} color={colors.textTertiary} /></IconButton>
        <IconButton label={t('assistant.helpfulNo')} onPress={onDown}><ThumbsDown size={iconSize.md} color={colors.textTertiary} /></IconButton>
        <IconButton label={t('assistant.flag')} onPress={onFlag}><Flag size={iconSize.md} color={colors.textTertiary} /></IconButton>
      </View>
    </View>
  );
}
