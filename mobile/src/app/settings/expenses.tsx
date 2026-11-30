import { useState } from 'react';
import { ScrollView, View } from 'react-native';

import { useDeleteExpense, useExpenses, useSaveExpense } from '@/api/hooks';
import { ApiError } from '@/api/client';
import { Button } from '@/components/ui/Button';
import { MoneyField, Segmented, TextField } from '@/components/ui/Inputs';
import { Txt } from '@/components/ui/Text';
import { Card, GroupCard, ListRow } from '@/components/ui/Surfaces';
import { EmptyState, ErrorState, Skeleton, useToast } from '@/components/ui/Overlays';
import { useSession } from '@/session/SessionProvider';
import { useI18n } from '@/i18n';
import { useTheme } from '@/theme/useTheme';
import { formatMoney, formatPercentBp, formatPeriodRange, isMoneyInput, todayAlmaty } from '@/lib/format';

const PERCENT = /^\d{1,3}([.,]\d{1,2})?$/;

type Kind = 'ads' | 'other';
type Mode = 'sum' | 'percent';  // К-37: суммой или % от оборота
const ISO = /^\d{4}-\d{2}-\d{2}$/;

// Расходы магазина на рекламу и прочее (docs/design.md, 12.18).
export default function ExpensesScreen() {
  const { t, locale } = useI18n();
  const { colors, spacing } = useTheme();
  const toast = useToast();
  const { shopId } = useSession();
  const list = useExpenses(shopId);
  const save = useSaveExpense(shopId);
  const del = useDeleteExpense(shopId);
  const [kind, setKind] = useState<Kind>('ads');
  const [mode, setMode] = useState<Mode>('sum');
  const [amount, setAmount] = useState('');
  const today = todayAlmaty();
  const [from, setFrom] = useState(today.slice(0, 8) + '01');
  const [to, setTo] = useState(today);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    const raw = amount.replace(/\s/g, '');
    if (mode === 'percent') {
      const pct = Number(raw.replace(',', '.'));
      if (!PERCENT.test(raw) || !(pct > 0 && pct <= 100)) return setError(t('settings.percentInvalid'));
    } else if (!isMoneyInput(amount) || !amount.trim()) return setError(t('cost.invalid'));
    if (!ISO.test(from) || !ISO.test(to) || from > to) return setError(t('common.errorBody'));
    try {
      const value = raw.replace(',', '.');
      await save.mutateAsync({ kind, ...(mode === 'percent' ? { percent: value } : { amount: value }), period_start: from, period_end: to });
      toast.show(t('settings.expenseSaved'));
      setAmount('');
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('common.unknownError'));
    }
  };

  if (list.isLoading) return <View style={{ padding: spacing.lg }}><Skeleton height={60} radius={16} /></View>;
  if (list.isError) return <ErrorState title={t('common.errorTitle')} onRetry={() => list.refetch()} />;
  const items = list.data?.items ?? [];

  return (
    <ScrollView contentContainerStyle={{ padding: spacing.lg, paddingBottom: 48, gap: spacing.md }} style={{ backgroundColor: colors.bg }} keyboardShouldPersistTaps="handled">
      <Txt variant="footnote" tone="secondary">{t('settings.expensesHint')}</Txt>

      {items.length === 0 ? <EmptyState title={t('settings.expensesEmpty')} /> : (
        <GroupCard>
          {items.map((e, i) => (
            <ListRow
              key={e.id}
              title={`${e.kind === 'ads' ? t('settings.kindAds') : t('settings.kindOther')} · ${formatPeriodRange(e.period_start, e.period_end, locale)}`}
              subtitle={e.percent_bp != null ? t('settings.percentOfSales', { pct: formatPercentBp(e.percent_bp) }) : undefined}
              right={<Txt variant="headline" numeric>{formatMoney(e.amount_minor)}</Txt>}
              onPress={() => del.mutate(e.id)}
              last={i === items.length - 1}
            />
          ))}
        </GroupCard>
      )}

      <Card style={{ gap: spacing.md }}>
        <Txt variant="title3">{t('settings.addExpense')}</Txt>
        <Segmented
          accessibilityLabel={t('settings.addExpense')}
          value={kind}
          options={[{ value: 'ads' as Kind, label: t('settings.kindAds') }, { value: 'other' as Kind, label: t('settings.kindOther') }]}
          onChange={setKind}
        />
        <Segmented
          accessibilityLabel={t('settings.expenseMode')}
          value={mode}
          options={[{ value: 'sum' as Mode, label: t('settings.modeSum') }, { value: 'percent' as Mode, label: t('settings.modePercent') }]}
          onChange={(m) => { setMode(m); setAmount(''); setError(null); }}
        />
        {mode === 'percent' ? (
          <TextField label={t('settings.percentLabel')} value={amount} onChangeText={(v) => { setAmount(v); setError(null); }}
            keyboardType="decimal-pad" placeholder="5" error={error ?? undefined} />
        ) : (
          <MoneyField label={t('settings.amount')} value={amount} onChangeText={(v) => { setAmount(v); setError(null); }} error={error} />
        )}
        {mode === 'percent' ? <Txt variant="footnote" tone="tertiary">{t('settings.percentHint')}</Txt> : null}
        <View style={{ flexDirection: 'row', gap: spacing.md }}>
          <View style={{ flex: 1 }}><TextField label={t('settings.periodFrom')} value={from} onChangeText={setFrom} keyboardType="numbers-and-punctuation" /></View>
          <View style={{ flex: 1 }}><TextField label={t('settings.periodTo')} value={to} onChangeText={setTo} keyboardType="numbers-and-punctuation" /></View>
        </View>
        <Button title={t('common.save')} onPress={submit} loading={save.isPending} fullWidth />
      </Card>
    </ScrollView>
  );
}
