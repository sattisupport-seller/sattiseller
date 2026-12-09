import { useState } from 'react';
import { Pressable, View } from 'react-native';
import { maskDateInput, moneyProblem, moneyProblemKey, rangeProblem } from '@/lib/validation';

import { useDeleteExpense, useExpenses, useProducts, useSaveExpense } from '@/api/hooks';
import { FormError, useSendError } from '@/components/FormError';
import { Button } from '@/components/ui/Button';
import { MoneyField, SearchField, Segmented, TextField } from '@/components/ui/Inputs';
import { Txt } from '@/components/ui/Text';
import { Card, GroupCard, ListRow } from '@/components/ui/Surfaces';
import { EmptyState, ErrorState, Skeleton, useToast, contentColumn, KeyboardScreen, KeyboardScrollView } from '@/components/ui/Overlays';
import { useSession } from '@/session/SessionProvider';
import { useI18n } from '@/i18n';
import { useTheme } from '@/theme/useTheme';
import { formatMoney, formatPercentBp, formatPeriodRange, todayAlmaty } from '@/lib/format';
import { layout, radii, radii as radiiT, sizes } from '@/theme/tokens';

const PERCENT = /^\d{1,3}([.,]\d{1,2})?$/;

type Kind = 'ads' | 'other';
type Mode = 'sum' | 'percent';  // К-37: суммой или % от оборота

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
  const [dateError, setDateError] = useState<string | null>(null);
  const send = useSendError();
  // К-38 (владелец 7.12): реклама конкретного товара; null — на все товары по доле продаж
  const [product, setProduct] = useState<{ id: string; name: string } | null>(null);
  const [picking, setPicking] = useState(false);
  const [q, setQ] = useState('');
  const products = useProducts(picking ? shopId : null, '30d', null, 'sales', q.trim());
  const productItems = products.data?.pages.flatMap((p) => p.items).slice(0, 30) ?? [];

  const submit = async () => {
    send.clear();
    const raw = amount.replace(/\s/g, '');
    if (mode === 'percent') {
      const pct = Number(raw.replace(',', '.'));
      if (!PERCENT.test(raw) || !(pct > 0 && pct <= 100)) return setError(t('settings.percentInvalid'));
    } else {
      const mp = moneyProblem(amount);
      if (mp) return setError(t(moneyProblemKey(mp)));
    }
    // Б-7: даты — свой текст и под датами, а не «проверьте интернет» под суммой
    const rp = rangeProblem(from, to);
    if (rp) return setDateError(rp === 'order' ? t('validation.rangeOrder') : t('validation.dateFormat'));
    setDateError(null);
    try {
      const value = raw.replace(',', '.');
      await save.mutateAsync({ kind, ...(mode === 'percent' ? { percent: value } : { amount: value }), period_start: from, period_end: to,
        product_id: kind === 'ads' ? product?.id ?? null : null });
      toast.show(t('settings.expenseSaved'));
      setAmount('');
      setError(null);
    } catch (e) {
      send.fail(e);
    }
  };

  if (list.isLoading) return <View style={{ padding: spacing.lg }}><Skeleton height={sizes.skeletonRow} radius={radii.lg} /></View>;
  if (list.isError) return <ErrorState title={t('common.errorTitle')} onRetry={() => list.refetch()} />;
  const items = list.data?.items ?? [];

  return (
    <KeyboardScreen>
      <KeyboardScrollView automaticallyAdjustKeyboardInsets contentContainerStyle={{ ...contentColumn, paddingTop: spacing.lg, paddingBottom: layout.contentBottom, gap: spacing.md }} style={{ backgroundColor: colors.bg }} keyboardShouldPersistTaps="handled">
        <Txt variant="footnote" tone="secondary">{t('settings.expensesHint')}</Txt>

        {items.length === 0 ? <EmptyState title={t('settings.expensesEmpty')} /> : (
          <GroupCard>
            {items.map((e, i) => (
              <ListRow
                key={e.id}
                title={`${e.kind === 'ads' ? t('settings.kindAds') : t('settings.kindOther')} · ${formatPeriodRange(e.period_start, e.period_end, locale)}`}
                subtitle={[
                  e.kind === 'ads' ? (e.product_name ?? t('settings.allProductsShort')) : null,
                  e.percent_bp != null ? t('settings.percentOfSales', { pct: formatPercentBp(e.percent_bp) }) : null,
                ].filter(Boolean).join(' · ') || undefined}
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
          {kind === 'ads' ? (
            <View style={{ gap: spacing.sm }}>
              <Txt variant="footnoteStrong" tone="secondary">{t('settings.expenseProduct')}</Txt>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`${t('settings.expenseProduct')}: ${product?.name ?? t('settings.allProducts')}`}
                onPress={() => setPicking((v) => !v)}
                style={{ minHeight: sizes.touchAndroid, borderRadius: radiiT.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface,
                  paddingHorizontal: spacing.lg, justifyContent: 'center' }}
              >
                <Txt variant="bodyMedium" numberOfLines={2}>{product?.name ?? t('settings.allProducts')}</Txt>
              </Pressable>
              {picking ? (
                <View style={{ gap: spacing.sm }}>
                  <SearchField value={q} onChangeText={setQ} placeholder={t('settings.searchProduct')} />
                  <GroupCard>
                    <ListRow title={t('settings.allProducts')} onPress={() => { setProduct(null); setPicking(false); }} last={productItems.length === 0} />
                    {productItems.map((p, i) => (
                      <ListRow key={p.product_id} title={p.name} subtitle={p.sku}
                        onPress={() => { setProduct({ id: p.product_id, name: p.name }); setPicking(false); setQ(''); }}
                        last={i === productItems.length - 1} />
                    ))}
                  </GroupCard>
                </View>
              ) : null}
            </View>
          ) : null}
          {/* Даты рядом, а на узком экране / крупном шрифте — друг под другом (дата не обрезается слева) */}
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.md }}>
            <View style={{ flexGrow: 1, flexBasis: sizes.dateField }}><TextField label={t('settings.periodFrom')} value={from} onChangeText={(v) => { setFrom(maskDateInput(v)); setDateError(null); }} keyboardType="number-pad" maxLength={10} /></View>
            <View style={{ flexGrow: 1, flexBasis: sizes.dateField }}><TextField label={t('settings.periodTo')} value={to} onChangeText={(v) => { setTo(maskDateInput(v)); setDateError(null); }} keyboardType="number-pad" maxLength={10} /></View>
          </View>
          {dateError ? <Txt variant="footnote" tone="danger" accessibilityRole="alert">{dateError}</Txt> : null}
          <FormError text={send.sendError?.text ?? null} onRetry={send.sendError?.retry && !save.isPending ? () => { void submit(); } : null} />
          <Button title={t('common.save')} onPress={submit} loading={save.isPending} fullWidth />
        </Card>
      </KeyboardScrollView>
    </KeyboardScreen>
  );
}
