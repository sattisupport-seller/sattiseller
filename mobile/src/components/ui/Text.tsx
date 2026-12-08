import { Text as RNText, type StyleProp, type TextProps, type TextStyle } from 'react-native';

import { fontScale, typography as typographyTokens } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

// Стили текста из docs/design.md, раздел 4.2 — значения в theme/tokens.ts.
export const typography = typographyTokens;

export type TextVariant = keyof typeof typography;
export type TextTone = 'primary' | 'secondary' | 'tertiary' | 'disabled' | 'success' | 'danger' | 'warning' | 'info' | 'onPrimary' | 'primaryText';

type Props = TextProps & {
  variant?: TextVariant;
  tone?: TextTone;
  align?: TextStyle['textAlign'];
  numeric?: boolean;
  style?: StyleProp<TextStyle>;
};

// Предел увеличения шрифта (docs/design.md, 4.3): KPI и подписи вкладок — до 1,4×, кнопки — до 1,6×, текст — до 2×.
function maxScale(variant: TextVariant): number {
  if (variant === 'kpi') return fontScale.kpi;
  if (variant === 'tabLabel') return fontScale.tab;
  if (variant === 'buttonL' || variant === 'buttonS' || variant === 'caption' || variant === 'captionStrong') return fontScale.control;
  return fontScale.text;
}

export function Txt({ variant = 'body', tone = 'primary', align, numeric, style, maxFontSizeMultiplier, ...rest }: Props) {
  const { colors, fonts } = useTheme();
  const v = typography[variant];
  const color = toneColor(tone, colors);
  const family = weightFamily(v.weight, fonts);
  return (
    <RNText
      maxFontSizeMultiplier={maxFontSizeMultiplier ?? maxScale(variant)}
      {...rest}
      style={[
        {
          fontSize: v.size,
          lineHeight: v.line,
          letterSpacing: v.tracking,
          fontFamily: family,
          color,
          textAlign: align,
          fontVariant: numeric ? ['tabular-nums'] : undefined,
        },
        style,
      ]}
    />
  );
}

function weightFamily(weight: string, fonts: { regular: string; medium: string; semibold: string; bold: string }) {
  switch (weight) {
    case 'bold':
      return fonts.bold;
    case 'semibold':
      return fonts.semibold;
    case 'medium':
      return fonts.medium;
    default:
      return fonts.regular;
  }
}

function toneColor(tone: TextTone, c: ReturnType<typeof useTheme>['colors']): string {
  switch (tone) {
    case 'secondary':
      return c.textSecondary;
    case 'tertiary':
      return c.textTertiary;
    case 'disabled':
      return c.textDisabled;
    case 'success':
      return c.success;
    case 'danger':
      return c.danger;
    case 'warning':
      return c.warning;
    case 'info':
      return c.info;
    case 'onPrimary':
      return c.onPrimary;
    case 'primaryText':
      return c.primary;
    default:
      return c.textPrimary;
  }
}
