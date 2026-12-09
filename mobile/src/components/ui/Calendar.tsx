// Календарь (D-9): сетка месяца вместо ввода «ГГГГ-ММ-ДД» с клавиатуры. Без нативных зависимостей —
// работает и в Expo Go. Клавиатура не открывается, поэтому лист «Период» на маленьком Android целиком виден (B-8).
import { CalendarDays, ChevronLeft, ChevronRight, CircleAlert } from 'lucide-react-native';
import { useState } from 'react';
import { Pressable, View } from 'react-native';

import { useI18n } from '@/i18n';
import { addMonths, formatLongDate, inRange, monthGrid, MONTHS, WEEKDAYS, ymOf, type Range, type Ym } from '@/lib/calendar';
import { todayAlmaty } from '@/lib/format';
import { hitSlop as slop, iconSize, sizes } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

import { Button } from './Button';
import { Sheet } from './Overlays';
import { Txt } from './Text';

type CalendarProps = {
  /** Выбранный день или диапазон (для одного дня to = null). */
  value: Range;
  onPickDay: (iso: string) => void;
  /** Месяц, который показать первым (ГГГГ-ММ-ДД любого дня). */
  initial: string;
  /** Дни позже этого нельзя выбрать (например, «сегодня» для периода отчёта). */
  maxDate?: string;
  testID?: string;
};

export function MonthCalendar({ value, onPickDay, initial, maxDate, testID }: CalendarProps) {
  const { colors, spacing, radii } = useTheme();
  const { t, locale } = useI18n();
  const [ym, setYm] = useState<Ym>(() => ymOf(initial));
  const weeks = monthGrid(ym);
  const today = todayAlmaty();
  const lang = locale;
  const nextYm = addMonths(ym, 1);
  const nextDisabled = !!maxDate && `${nextYm.y}-${String(nextYm.m).padStart(2, '0')}-01` > maxDate;

  return (
    <View style={{ gap: spacing.sm }} testID={testID}>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
        <Pressable accessibilityRole="button" accessibilityLabel={t('calendar.prevMonth')} hitSlop={slop.lg}
          onPress={() => setYm((v) => addMonths(v, -1))}
          style={{ minWidth: sizes.touchAndroid, minHeight: sizes.touchAndroid, alignItems: 'center', justifyContent: 'center' }}>
          <ChevronLeft size={iconSize.lg} color={colors.primary} />
        </Pressable>
        <Txt variant="headline" accessibilityRole="header">{MONTHS[lang][ym.m - 1]} {ym.y}</Txt>
        <Pressable accessibilityRole="button" accessibilityLabel={t('calendar.nextMonth')} hitSlop={slop.lg}
          accessibilityState={{ disabled: nextDisabled }} disabled={nextDisabled}
          onPress={() => setYm((v) => addMonths(v, 1))}
          style={{ minWidth: sizes.touchAndroid, minHeight: sizes.touchAndroid, alignItems: 'center', justifyContent: 'center', opacity: nextDisabled ? 0.3 : 1 }}>
          <ChevronRight size={iconSize.lg} color={colors.primary} />
        </Pressable>
      </View>
      <View style={{ flexDirection: 'row' }}>
        {WEEKDAYS[lang].map((w) => (
          <Txt key={w} variant="footnote" tone="tertiary" align="center" style={{ flex: 1 }} maxFontSizeMultiplier={1.3}>{w}</Txt>
        ))}
      </View>
      {weeks.map((week, wi) => (
        <View key={wi} style={{ flexDirection: 'row' }}>
          {week.map((day, di) => {
            if (!day) return <View key={di} style={{ flex: 1, minHeight: sizes.touchAndroid }} />;
            const disabled = !!maxDate && day > maxDate;
            const edge = day === value.from || day === (value.to ?? value.from);
            const inside = inRange(day, value);
            return (
              <Pressable
                key={di}
                accessibilityRole="button"
                accessibilityLabel={formatLongDate(day, lang)}
                accessibilityState={{ selected: inside, disabled }}
                disabled={disabled}
                onPress={() => onPickDay(day)}
                style={{ flex: 1, minHeight: sizes.touchAndroid, alignItems: 'center', justifyContent: 'center',
                  backgroundColor: inside && !edge ? colors.primarySoft : 'transparent' }}
              >
                <View style={{ minWidth: 36, minHeight: 36, borderRadius: radii.md, alignItems: 'center', justifyContent: 'center',
                  backgroundColor: edge ? colors.primary : 'transparent',
                  // сегодняшний день — тонкая рамка, чтобы было от чего отсчитывать
                  borderWidth: day === today && !edge ? 1 : 0, borderColor: colors.primary }}>
                  <Txt variant="body" numeric maxFontSizeMultiplier={1.3}
                    tone={edge ? 'onPrimary' : disabled ? 'disabled' : 'primary'}>
                    {Number(day.slice(8))}
                  </Txt>
                </View>
              </Pressable>
            );
          })}
        </View>
      ))}
    </View>
  );
}

/** Поле даты: показывает выбранный день, по нажатию — лист с календарём. */
export function DateField({ label, value, onChange, error, maxDate, initial, placeholder, testID }: {
  label?: string;
  value: string;
  onChange: (iso: string) => void;
  error?: string | null;
  maxDate?: string;
  /** Месяц по умолчанию, если дата ещё не выбрана. */
  initial: string;
  placeholder?: string;
  testID?: string;
}) {
  const { colors, spacing, radii } = useTheme();
  const { t, locale } = useI18n();
  const [open, setOpen] = useState(false);
  const lang = locale;
  const shown = value ? formatLongDate(value, lang) : placeholder ?? t('calendar.pick');
  return (
    <View style={{ gap: spacing.sm }}>
      {label ? <Txt variant="subheadMedium" tone="secondary">{label}</Txt> : null}
      <Pressable
        testID={testID}
        accessibilityRole="button"
        accessibilityLabel={`${label ? `${label}: ` : ''}${shown}`}
        onPress={() => setOpen(true)}
        style={{ minHeight: sizes.input, borderRadius: radii.md, borderWidth: error ? 2 : 1,
          borderColor: error ? colors.danger : colors.borderStrong, backgroundColor: colors.surface,
          paddingHorizontal: spacing.lg, flexDirection: 'row', alignItems: 'center', gap: spacing.sm }}
      >
        <CalendarDays size={iconSize.md} color={colors.textTertiary} />
        <Txt variant="body" tone={value ? 'primary' : 'tertiary'} style={{ flex: 1 }}>{shown}</Txt>
      </Pressable>
      {error ? (
        <View style={{ flexDirection: 'row', gap: spacing.xs, alignItems: 'center' }}>
          <CircleAlert size={iconSize.sm} color={colors.danger} />
          <Txt variant="footnote" tone="danger" style={{ flex: 1 }}>{error}</Txt>
        </View>
      ) : null}
      <Sheet visible={open} onClose={() => setOpen(false)} title={label ?? t('calendar.pick')}>
        <MonthCalendar
          value={{ from: value || null, to: null }}
          initial={value || initial}
          maxDate={maxDate}
          onPickDay={(d) => { onChange(d); setOpen(false); }}
        />
        <Button title={t('common.close')} variant="text" onPress={() => setOpen(false)} fullWidth />
      </Sheet>
    </View>
  );
}
