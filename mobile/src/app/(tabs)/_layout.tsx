import { Tabs } from 'expo-router';
import { useWindowDimensions } from 'react-native';
import { CircleUser, LayoutDashboard, Package, Receipt, Sparkles } from 'lucide-react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAssistantEnabled } from '@/api/hooks';
import { useI18n } from '@/i18n';
import { useTheme } from '@/theme/useTheme';
import { Txt } from '@/components/ui/Text';
import { iconSize, sizes, typography } from '@/theme/tokens';

const MAX_LABEL_SCALE = 1.4; // подписи вкладок — до 1,4× (docs/design.md 4.3)

// Пять вкладок (docs/design.md, 10.18): Обзор, Заказы, Товары, Помощник, Профиль.
// Помощник выключен на запуске: вкладка скрыта (href: null), без заглушек.
export default function TabsLayout() {
  const { t } = useI18n();
  const { colors, fonts } = useTheme();
  const assistantOn = useAssistantEnabled();
  const insets = useSafeAreaInsets();
  const { fontScale } = useWindowDimensions();
  // QA-UI-1: стандартная высота панели (49) меньше иконки 28 + подписи 14 с отступами — подпись обрезалась снизу.
  // Своя высота включает нижнюю безопасную зону и рост подписи при крупном шрифте.
  const labelGrow = Math.ceil(typography.tabLabel.line * (Math.min(Math.max(fontScale, 1), MAX_LABEL_SCALE) - 1));
  const tabBarHeight = sizes.tabBar + labelGrow + insets.bottom;
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarHideOnKeyboard: true, // панель вкладок не поднимается над клавиатурой (Android)
        tabBarActiveTintColor: colors.primary,
        tabBarInactiveTintColor: colors.textTertiary,
        tabBarStyle: { backgroundColor: colors.surface, borderTopColor: colors.divider, height: tabBarHeight },
        tabBarLabelStyle: { fontFamily: fonts.medium, fontSize: typography.tabLabel.size },
        // подписи вкладок: до 1,4× (docs/design.md 4.3), «Помощник» не обрезается — шрифт ужимается под ширину
        tabBarLabel: ({ color, children }) => (
          <Txt variant="tabLabel" numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.8} style={{ color }}>{children}</Txt>
        ),
      }}
    >
      <Tabs.Screen name="index" options={{ title: t('tabs.overview'), tabBarIcon: ({ color }) => <LayoutDashboard color={color} size={iconSize.lg} /> }} />
      <Tabs.Screen name="orders" options={{ title: t('tabs.orders'), tabBarIcon: ({ color }) => <Receipt color={color} size={iconSize.lg} /> }} />
      <Tabs.Screen name="products" options={{ title: t('tabs.products'), tabBarIcon: ({ color }) => <Package color={color} size={iconSize.lg} /> }} />
      <Tabs.Screen name="assistant" options={{ title: t('tabs.assistant'), href: assistantOn ? undefined : null, tabBarIcon: ({ color }) => <Sparkles color={color} size={iconSize.lg} /> }} />
      <Tabs.Screen name="profile" options={{ title: t('tabs.profile'), tabBarIcon: ({ color }) => <CircleUser color={color} size={iconSize.lg} /> }} />
    </Tabs>
  );
}
