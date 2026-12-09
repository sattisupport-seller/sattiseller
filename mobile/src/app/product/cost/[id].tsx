import { useLocalSearchParams, useRouter } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Pressable, View } from 'react-native';

import { useMissingCosts, useProduct, useSaveCost, useCancelCost, type CostInput } from '@/api/hooks';
import { apiErrorText, isRetryable } from '@/api/errorText';
import { FormError } from '@/components/FormError';
import { Button } from '@/components/ui/Button';
import { MoneyField, TextField } from '@/components/ui/Inputs';
import { Txt } from '@/components/ui/Text';
import { useToast, contentColumn, KeyboardScreen, KeyboardScrollView } from '@/components/ui/Overlays';
import { Card } from '@/components/ui/Surfaces';
import { useSession } from '@/session/SessionProvider';
import { useI18n } from '@/i18n';
import { useTheme } from '@/theme/useTheme';
import { minorToInput, previewProfitPerSale, priceGuardView, unitCostsFromInputs } from '@/lib/calc';
import { formatMoney, formatPercentBp, todayAlmaty } from '@/lib/format';
import { dateProblem, moneyProblem, moneyProblemKey } from '@/lib/validation';
import { DateField } from '@/components/ui/Calendar';
import { formatLongDate } from '@/lib/calendar';
import { ABOVE_PRICE_FACTOR, isFutureDate, purchaseWarning } from '@/lib/softWarnings';
import { layout, sizes, spacing as sp } from '@/theme/tokens';

type Mode = 'all' | 'today' | 'date';
type Field = 'purchase' | 'delivery' | 'packaging' | 'other' | 'marketing' | 'stock' | 'date';

// Изменение затрат (docs/design.md, 12.10): поля в тенге, дата начала действия, отмена через тост.
export default function CostScreen() {
  // from=economy — открыто из «Экономики одной продажи»: поля с теми цифрами, что видны в этом блоке (К-38)
  const { id, from, period } = useLocalSearchParams<{ id: string; from?: string; period?: string }>();
  const { t, locale } = useI18n();
  const { colors, spacing, radii } = useTheme();
  const router = useRouter();
  const toast = useToast();
  const { shopId } = useSession();
  const productId = String(id);
  const viewPeriod = period === '7d' || period === '90d' ? period : '30d';
  const product = useProduct(shopId, productId, viewPeriod);
  const save = useSaveCost(shopId, productId);
  const cancel = useCancelCost(shopId);
  // К-24: пока остаток не указан, он обязателен вместе с себестоимостью (0 — можно)
  const unconfigured = useMissingCosts(shopId).data?.items.find((i) => i.product_id === productId);
  const needsStock = unconfigured?.needs_stock === true;
  const stockHint = unconfigured?.stock_hint ?? null;
  const [stock, setStock] = useState<string | null>(null);
  const stockValue = stock ?? (stockHint !== null ? String(stockHint) : '');

  const [purchase, setPurchase] = useState('');
  const [delivery, setDelivery] = useState('');
  const [packaging, setPackaging] = useState('');
  const [other, setOther] = useState('');
  const [marketing, setMarketing] = useState('');
  // К-38 (владелец 7.12): по умолчанию — ко всей истории, чтобы «Экономика одной продажи» сразу пересчиталась
  const [mode, setMode] = useState<Mode>('all');
  const [date, setDate] = useState('');
  const [error, setError] = useState<string | null>(null);
  // Б-7: у какого поля ошибка — текст показываем под ним (и повторяем у кнопки)
  const [errorField, setErrorField] = useState<Field | null>(null);
  const fail = (field: Field, text: string) => { setErrorField(field); setError(text); };
  const fieldError = (field: Field) => (errorField === field ? error : null);
  const clearError = () => { setError(null); setErrorField(null); };
  // Б-7: ошибка отправки (нет сети, сервер) — отдельно от ошибки поля, с «Повторить»
  const [sendError, setSendError] = useState<{ text: string; retry: boolean } | null>(null);
  const soldCount = product.data?.product.sold_qty ?? 0;
  // К-38: поля открываются с текущими затратами — поправить одну цифру, не вводя остальные заново
  const current = product.data?.current_cost ?? null;
  const econ = from === 'economy' ? product.data?.economics ?? null : null;
  // Б-7 (N7): живой итог «Прибыль с продажи» — при любом входе в форму, а не только из «Экономики одной продажи»
  const econView = product.data?.economics ?? null;
  const prefilled = useRef(false);
  useEffect(() => {
    if (prefilled.current || !current) return;
    prefilled.current = true;
    if (econ) {
      // «Закупка и доставка до склада» в экономике — одной строкой: доставку берём из текущих затрат, остальное — закупка
      const pd = econ.purchase_delivery_minor ?? econ.landed_minor;
      const del = current.delivery_to_warehouse_minor <= pd ? current.delivery_to_warehouse_minor : 0;
      setPurchase((v) => v || minorToInput(pd - del));
      setDelivery((v) => v || minorToInput(del));
      setPackaging((v) => v || minorToInput(econ.packaging_minor ?? 0));
      setOther((v) => v || minorToInput(econ.other_cost_minor ?? 0));
      setMarketing((v) => v || minorToInput((econ.marketing_minor ?? 0) - (econ.ads_minor ?? 0)));
      return;
    }
    setPurchase((v) => v || minorToInput(current.purchase_minor));
    setDelivery((v) => v || minorToInput(current.delivery_to_warehouse_minor));
    setPackaging((v) => v || minorToInput(current.packaging_minor));
    setOther((v) => v || minorToInput(current.other_minor));
    setMarketing((v) => v || minorToInput(current.marketing_minor ?? 0));
  }, [current, econ]);

  // К-38: «Прибыль с продажи» пересчитывается при вводе — цена и вычеты Kaspi из экономики, затраты из полей
  const unitCosts = unitCostsFromInputs([purchase, delivery, packaging, other, marketing]);
  const livePreview = econView ? previewProfitPerSale(econView, unitCosts) : null;
  // этап 2: минимальная цена и режим НДС — те же, что в карточке товара и на «Обзоре»
  const guard = priceGuardView(product.data?.price_guard);
  // Б-7: мягкие предупреждения — сохранение не блокируют
  const refPrice = econView?.avg_price_minor ?? product.data?.price_guard?.avg_price_minor ?? null;
  const pWarn = purchaseWarning(purchase, refPrice);
  const pWarnText = !pWarn ? null
    : pWarn.kind === 'zero' ? t('softWarn.purchaseZero')
    : pWarn.kind === 'abovePrice' ? t('softWarn.purchaseAbovePrice', { times: ABOVE_PRICE_FACTOR, price: formatMoney(pWarn.priceMinor) })
    : t('softWarn.purchaseHuge');
  const futureDate = mode === 'date' && isFutureDate(date, todayAlmaty());

  const submit = async () => {
    // Б-7: текст по причине — пусто, минус, лишние знаки после запятой, слишком много цифр, буквы
    const pp = moneyProblem(purchase);
    if (pp) return fail('purchase', pp === 'empty' ? t('cost.invalid') : t(moneyProblemKey(pp)));
    const optional: [Field, string, string][] = [
      ['delivery', delivery, t('cost.deliveryWh')],
      ['packaging', packaging, t('cost.packaging')],
      ['other', other, t('cost.other')],
      ['marketing', marketing, t('cost.marketing')],
    ];
    for (const [field, value, label] of optional) {
      if (value.trim() === '') continue;
      const p = moneyProblem(value);
      if (p) return fail(field, t('validation.inField', { field: label, problem: t(moneyProblemKey(p)) }));
    }
    if (needsStock && !/^\d{1,7}$/.test(stockValue.trim())) return fail('stock', t('cost.stockRequired'));
    if (mode === 'date' && dateProblem(date)) return fail('date', t('validation.dateFormat'));
    const body: CostInput = {
      purchase: purchase.replace(/\s/g, '').replace(',', '.'),
      delivery_to_warehouse: (delivery || '0').replace(/\s/g, '').replace(',', '.'),
      packaging: (packaging || '0').replace(/\s/g, '').replace(',', '.'),
      other: (other || '0').replace(/\s/g, '').replace(',', '.'),
      marketing: (marketing || '0').replace(/\s/g, '').replace(',', '.'),
      apply_to_history: mode === 'all' ? true : mode === 'today' ? false : null,
      effective_from: mode === 'date' ? date : null,
      stock_qty: needsStock ? Number(stockValue.trim()) : null,
    };
    clearError();
    setSendError(null);
    try {
      const created = await save.mutateAsync(body);
      toast.show(t('cost.saved'), {
        label: t('cost.undo'),
        onPress: () => cancel.mutate(created.id),
      });
      router.back();
    } catch (e) {
      setSendError({ text: apiErrorText(e, t), retry: isRetryable(e) });
    }
  };

  return (
    <KeyboardScreen>
      <KeyboardScrollView keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets contentContainerStyle={{ ...contentColumn, paddingTop: spacing.lg, paddingBottom: layout.contentBottom, gap: spacing.lg }} style={{ backgroundColor: colors.bg }}>
        <Txt variant="footnote" tone="tertiary">{t('cost.unitHint')}</Txt>
        {econView ? (
          <Card>
            <Line label={t('productDetail.avgPrice')} value={formatMoney(econView.avg_price_minor)} />
          </Card>
        ) : null}
        <MoneyField label={t('cost.purchase')} value={purchase} onChangeText={(v) => { setPurchase(v); clearError(); }} error={fieldError('purchase')} />
        {pWarnText && !fieldError('purchase') ? <SoftWarning text={pWarnText} testID="cost-purchase-warning" /> : null}
        <MoneyField label={t('cost.deliveryWh')} value={delivery} onChangeText={(v) => { setDelivery(v); clearError(); }} error={fieldError('delivery')} />
        <MoneyField label={t('cost.packaging')} value={packaging} onChangeText={(v) => { setPackaging(v); clearError(); }} error={fieldError('packaging')} />
        <MoneyField label={t('cost.other')} value={other} onChangeText={(v) => { setOther(v); clearError(); }} error={fieldError('other')} />
        <MoneyField label={t('cost.marketing')} value={marketing} onChangeText={(v) => { setMarketing(v); clearError(); }} error={fieldError('marketing')} />
        {econView && livePreview !== null ? (
          <Card style={{ gap: spacing.sm }}>
            {econView.ads_minor ? <Line label={t('cost.adsFromExpenses')} value={formatMoney(-econView.ads_minor)} /> : null}
            <Line label={t('productDetail.commission', { pct: formatPercentBp(econView.commission_bp) })} value={formatMoney(-econView.commission_minor)} />
            <Line label={t('productDetail.delivery')} value={formatMoney(-econView.delivery_minor)} />
            {econView.tax_minor != null ? <Line label={t('profit.steps.tax')} value={formatMoney(-econView.tax_minor)} /> : null}
            <View style={{ height: sizes.hairline, backgroundColor: colors.divider }} />
            <Line label={t('productDetail.profitPerSale')} value={formatMoney(livePreview, 'auto')} strong />
            <Txt variant="footnote" tone="tertiary">{t('cost.fromKaspi')}</Txt>
            {livePreview < 0 ? <Txt variant="subhead" tone="danger">{t('cost.belowMinPreview')}</Txt> : null}
            {guard ? (
              <>
                <View style={{ height: sizes.hairline, backgroundColor: colors.divider }} />
                {guard.minPriceMinor != null ? (
                  <Txt variant="subhead" tone="secondary" testID="cost-min-price">{t('cost.minPriceSaved', { min: formatMoney(guard.minPriceMinor) })}</Txt>
                ) : null}
                <Txt variant="footnote" tone="tertiary">{guard.vatPayer ? t('cost.vatOn') : t('cost.vatOff')}</Txt>
              </>
            ) : null}
          </Card>
        ) : null}
        {needsStock ? (
          <TextField
            label={t('cost.stock')}
            value={stockValue}
            onChangeText={(v) => { setStock(v.replace(/\D/g, '').slice(0, 7)); clearError(); }}
            error={fieldError('stock')}
            keyboardType="number-pad"
            hint={stockHint !== null && stock === null ? t('cost.stockFromPrice') : t('cost.stockHint')}
          />
        ) : null}

        <View style={{ gap: spacing.sm }}>
          <Txt variant="footnoteStrong" tone="secondary">{t('cost.effectiveFrom')}</Txt>
          {([
            { value: 'all', label: t('cost.allHistory'), show: true },
            { value: 'today', label: t('cost.fromToday'), show: true },
            { value: 'date', label: t('cost.pickDate'), show: true },
          ] as { value: Mode; label: string; show: boolean }[])
            .filter((o) => o.show)
            .map((o) => (
              <Pressable
                key={o.value}
                accessibilityRole="radio"
                accessibilityState={{ selected: mode === o.value }}
                onPress={() => setMode(o.value)}
                style={{
                  minHeight: sizes.touchAndroid,
                  borderRadius: radii.md,
                  borderWidth: 1,
                  borderColor: mode === o.value ? colors.primary : colors.border,
                  backgroundColor: mode === o.value ? colors.primarySoft : colors.surface,
                  paddingHorizontal: spacing.lg,
                  flexDirection: 'row',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                }}
              >
                <Txt variant="bodyMedium">{o.label}</Txt>
                <View style={{ width: sizes.radio, height: sizes.radio, borderRadius: sizes.radio / 2, borderWidth: 2, borderColor: mode === o.value ? colors.primary : colors.borderStrong, backgroundColor: mode === o.value ? colors.primary : 'transparent' }} />
              </Pressable>
            ))}
          {mode === 'date' ? (
            <DateField value={date} onChange={(v) => { setDate(v); clearError(); }} initial={todayAlmaty()} placeholder={t('calendar.tapToPick')} error={fieldError('date')} testID="cost-date" />
          ) : null}
          {futureDate && !fieldError('date') ? <SoftWarning text={t('softWarn.futureDate', { date: formatLongDate(date, locale) })} testID="cost-future-warning" /> : null}
        </View>

        <Card>
          <Txt variant="subhead" tone="secondary">
            {mode === 'today' ? t('cost.noRecalc') : t('cost.recalc', { count: soldCount })}
          </Txt>
        </Card>

        {/* Ошибка повторяется у кнопки: верхнее поле могло уйти за экран, и нажатие выглядело «ничего не произошло» */}
        <FormError
          text={sendError?.text ?? error}
          onRetry={sendError?.retry && !save.isPending ? () => { void submit(); } : null}
          testID="cost-send-error"
        />
        <Button title={t('common.save')} onPress={submit} loading={save.isPending} fullWidth />
      </KeyboardScrollView>
    </KeyboardScreen>
  );
}

// 170000 → «1700», 190050 → «1900.5»
function Line({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: sp.md }}>
      <Txt variant={strong ? 'headline' : 'subhead'} tone={strong ? 'primary' : 'secondary'} style={{ flex: 1 }}>{label}</Txt>
      <Txt variant={strong ? 'headline' : 'bodyMedium'} numeric align="right" style={{ flexShrink: 1, maxWidth: '60%' }}>{value}</Txt>
    </View>
  );
}

// Б-7: мягкое предупреждение — жёлтым, с пометкой, что сохранить можно
function SoftWarning({ text, testID }: { text: string; testID?: string }) {
  const { t } = useI18n();
  return (
    <Txt variant="footnote" tone="warning" testID={testID} accessibilityLiveRegion="polite">
      {text} {t('softWarn.canSave')}
    </Txt>
  );
}
