import type { ReactNode } from 'react';
import { Pressable, View } from 'react-native';
import { useRouter } from 'expo-router';
import { ChevronLeft } from 'lucide-react-native';

import { hitSlop as slop, iconSize, spacing as sp } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

import { Txt } from './Text';

// Шапка корневого экрана вкладки: title1 слева, строка subhead, до двух кнопок справа (docs/design.md, 10.19).
export function TabHeader({ title, subtitle, right }: { title: string; subtitle?: ReactNode; right?: ReactNode }) {
  const { spacing } = useTheme();
  return (
    <View style={{ flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', paddingTop: spacing.md, paddingBottom: spacing.md }}>
      <View style={{ flex: 1, gap: sp.xs }}>
        <Txt variant="title1" accessibilityRole="header">{title}</Txt>
        {subtitle ? <View style={{ flexDirection: 'row', alignItems: 'center', gap: sp.sm, flexWrap: 'wrap' }}>{subtitle}</View> : null}
      </View>
      {right ? <View style={{ flexDirection: 'row', gap: sp.xs, marginLeft: sp.sm }}>{right}</View> : null}
    </View>
  );
}

/** Кнопка назад для модальных экранов, если системная шапка не используется. */
export function BackButton({ label }: { label: string }) {
  const router = useRouter();
  const { colors } = useTheme();
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={() => router.back()} hitSlop={slop.lg} style={{ flexDirection: 'row', alignItems: 'center', gap: sp['2xs'], minHeight: sp['4xl'] + sp.xs }}>
      <ChevronLeft size={iconSize.lg} color={colors.primary} />
      <Txt variant="body" tone="primaryText">{label}</Txt>
    </Pressable>
  );
}
