import { Search, X, CircleAlert, Eye, EyeOff } from 'lucide-react-native';
import { useState, type ReactNode } from 'react';
import { Pressable, StyleSheet, TextInput, View, type KeyboardTypeOptions } from 'react-native';

import { fontScale, hitSlop as slop, iconSize, sizes, spacing as sp, typography } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

import { Txt } from './Text';

type FieldProps = {
  label?: string;
  value: string;
  onChangeText: (v: string) => void;
  placeholder?: string;
  error?: string | null;
  hint?: string;
  keyboardType?: KeyboardTypeOptions;
  autoCapitalize?: 'none' | 'sentences';
  suffix?: string;
  secure?: boolean;
  accessibilityLabel?: string;
  autoFocus?: boolean;
  maxLength?: number;
  returnKeyType?: 'done' | 'next' | 'search';
  onSubmitEditing?: () => void;
  multiline?: boolean;
  minHeight?: number;
  testID?: string;
};

// Поля ввода: высота 52, радиус 12, рамка 1 pt; фокус — рамка 2 pt primary; ошибка — danger (docs/design.md, 10.3).
export function TextField({
  label, value, onChangeText, placeholder, error, hint, keyboardType, autoCapitalize = 'none', suffix,
  secure, accessibilityLabel, autoFocus, maxLength, returnKeyType, onSubmitEditing, multiline, minHeight, testID,
}: FieldProps) {
  const { colors, spacing, radii, fonts } = useTheme();
  const [focused, setFocused] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const borderColor = error ? colors.danger : focused ? colors.primary : colors.borderStrong;
  const borderWidth = error || focused ? 2 : 1;

  return (
    <View style={{ gap: sp.sm }}>
      {label ? <Txt variant="subheadMedium" tone="secondary">{label}</Txt> : null}
      <View
        style={[
          styles.field,
          {
            backgroundColor: colors.surface,
            borderColor,
            borderWidth,
            borderRadius: radii.md,
            paddingHorizontal: spacing.lg,
            minHeight: multiline ? minHeight ?? sizes.inputMultiline : sizes.input,
            alignItems: multiline ? 'flex-start' : 'center',
            paddingVertical: multiline ? spacing.md : spacing.xs,
          },
        ]}
      >
        <TextInput
          testID={testID}
          accessibilityLabel={accessibilityLabel ?? label ?? placeholder}
          value={value}
          onChangeText={onChangeText}
          placeholder={placeholder}
          placeholderTextColor={colors.textTertiary}
          keyboardType={keyboardType}
          autoCapitalize={autoCapitalize}
          autoCorrect={false}
          autoFocus={autoFocus}
          secureTextEntry={secure && !revealed}
          maxLength={maxLength}
          returnKeyType={returnKeyType}
          onSubmitEditing={onSubmitEditing}
          multiline={multiline}
          maxFontSizeMultiplier={fontScale.text}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          style={[
            styles.input,
            { color: colors.textPrimary, fontFamily: fonts.regular, textAlignVertical: multiline ? 'top' : 'center' },
            multiline ? { minHeight: sizes.inputMultiline - spacing.lg, width: '100%' } : null,
          ]}
        />
        {suffix ? <Txt variant="body" tone="tertiary">{suffix}</Txt> : null}
        {secure ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={revealed ? 'Скрыть' : 'Показать'}
            onPress={() => setRevealed((r) => !r)}
            hitSlop={slop.lg}
            style={{ paddingLeft: spacing.sm }}
          >
            {revealed ? <EyeOff size={iconSize.md} color={colors.textTertiary} /> : <Eye size={iconSize.md} color={colors.textTertiary} />}
          </Pressable>
        ) : null}
      </View>
      {error ? (
        <View style={styles.row}>
          <CircleAlert size={iconSize.sm} color={colors.danger} />
          <Txt variant="footnote" tone="danger" style={{ flex: 1 }}>{error}</Txt>
        </View>
      ) : hint ? (
        <Txt variant="footnote" tone="tertiary">{hint}</Txt>
      ) : null}
    </View>
  );
}

/** Денежное поле: цифровая клавиатура, суффикс ₸ справа. Сумма уходит на сервер строкой. */
export function MoneyField(props: Omit<FieldProps, 'keyboardType' | 'suffix'>) {
  return <TextField {...props} keyboardType="decimal-pad" suffix="₸" />;
}

type SearchProps = {
  value: string;
  onChangeText: (v: string) => void;
  placeholder: string;
};

// Поиск: высота 44, фон surfaceAlt, без рамки (docs/design.md, 10.4).
export function SearchField({ value, onChangeText, placeholder }: SearchProps) {
  const { colors, radii, spacing, fonts } = useTheme();
  return (
    <View style={[styles.search, { backgroundColor: colors.surfaceAlt, borderRadius: radii.md, paddingHorizontal: spacing.md }]}>
      <Search size={iconSize.md} color={colors.textTertiary} />
      <TextInput
        accessibilityLabel={placeholder}
        value={value}
        onChangeText={onChangeText}
        placeholder={placeholder}
        placeholderTextColor={colors.textTertiary}
        autoCapitalize="none"
        autoCorrect={false}
        returnKeyType="search"
        maxFontSizeMultiplier={fontScale.text}
        style={[styles.input, { color: colors.textPrimary, fontFamily: fonts.regular, marginLeft: spacing.sm }]}
      />
      {value ? (
        <Pressable accessibilityRole="button" accessibilityLabel="Очистить" onPress={() => onChangeText('')} hitSlop={slop.lg}>
          <X size={iconSize.md} color={colors.textTertiary} />
        </Pressable>
      ) : null}
    </View>
  );
}

type SegmentedProps<T extends string> = {
  value: T | null;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
  accessibilityLabel?: string;
};

// Переключатель периода и вида (docs/design.md, 10.5): высота 36, радиус 10, выбранный сегмент — surface.
export function Segmented<T extends string>({ value, options, onChange, accessibilityLabel }: SegmentedProps<T>) {
  const { colors, radii, fonts } = useTheme();
  return (
    <View
      accessibilityRole="tablist"
      accessibilityLabel={accessibilityLabel}
      style={[styles.segmented, { backgroundColor: colors.surfaceAlt, borderRadius: radii.sm }]}
    >
      {options.map((o) => {
        const selected = o.value === value;
        return (
          <Pressable
            key={o.value}
            accessibilityRole="tab"
            accessibilityState={{ selected }}
            accessibilityLabel={o.label}
            onPress={() => onChange(o.value)}
            style={[
              styles.segment,
              {
                backgroundColor: selected ? colors.surface : 'transparent',
                borderRadius: radii.sm - sp['2xs'],
                shadowColor: '#101828',
                shadowOpacity: selected && colors.bg !== '#0C0F16' ? 0.08 : 0,
                shadowRadius: sp['2xs'],
                shadowOffset: { width: 0, height: sizes.hairline },
                elevation: selected ? 1 : 0,
              },
            ]}
          >
            <Txt variant="subhead" tone={selected ? 'primary' : 'secondary'} align="center" maxFontSizeMultiplier={fontScale.control}
              numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.75}
              style={{ fontFamily: selected ? fonts.semibold : fonts.medium }}>
              {o.label}
            </Txt>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Row({ children }: { children: ReactNode }) {
  return <View style={styles.row}>{children}</View>;
}

const styles = StyleSheet.create({
  field: { flexDirection: 'row', flex: 0 },
  input: { flex: 1, fontSize: typography.body.size, paddingVertical: 0 },
  row: { flexDirection: 'row', alignItems: 'center', gap: sp.sm },
  // высоты — минимальные: при крупном шрифте элемент растёт, а не обрезает текст
  search: { minHeight: sizes.search, flexDirection: 'row', alignItems: 'center' },
  segmented: { flexDirection: 'row', padding: sp['2xs'], minHeight: sizes.segmented },
  segment: { flex: 1, alignItems: 'center', justifyContent: 'center', minHeight: sizes.segmented - sp.xs, minWidth: sizes.touch, paddingHorizontal: sp.xs },
});
