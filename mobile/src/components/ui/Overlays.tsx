import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ComponentRef, type ReactNode } from 'react';
import {
  AccessibilityInfo, Animated, Keyboard, KeyboardAvoidingView, Modal, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, useWindowDimensions,
  View, type ScrollViewProps, type ViewStyle,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { CircleAlert, Inbox } from 'lucide-react-native';

import { iconSize, layout, sizes, spacing as sp } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

import { Button } from './Button';
import { Txt } from './Text';

// Лист снизу: верхние углы 20, ручка 36×4, затемнение overlay (docs/design.md, 10.12).
// Помещается в любой экран: высота не больше 90% видимой области (под строкой состояния),
// содержимое прокручивается, клавиатура поднимает лист (поле ввода и кнопка остаются видны),
// снизу — отступ от полоски «домой» / системных кнопок; на планшете — колонка по центру.
export function Sheet({ visible, onClose, title, children }: {
  visible: boolean; onClose: () => void; title?: string; children: ReactNode;
}) {
  const { colors, radii, spacing } = useTheme();
  const insets = useSafeAreaInsets();
  const { height } = useWindowDimensions();
  // Клавиатура: KeyboardAvoidingView внутри Modal на Android то не срабатывал (SE — лист под клавиатурой),
  // то срабатывал вместе с системным сжатием окна (Pro Max — лист под часами). Считаем сами: сколько клавиатура
  // перекрывает низ слоя листа (0, если система уже сжала окно), и на столько поднимаем лист и уменьшаем его высоту.
  const rootRef = useRef<ComponentRef<typeof View>>(null);
  const [kbTop, setKbTop] = useState<number | null>(null);
  const [root, setRoot] = useState<{ y: number; h: number } | null>(null);
  useEffect(() => {
    if (!visible) return;
    const showEvt = Platform.OS === 'ios' ? 'keyboardWillShow' : 'keyboardDidShow';
    const hideEvt = Platform.OS === 'ios' ? 'keyboardWillHide' : 'keyboardDidHide';
    const a = Keyboard.addListener(showEvt, (e) => setKbTop(e.endCoordinates.screenY));
    const b = Keyboard.addListener(hideEvt, () => setKbTop(null));
    return () => { a.remove(); b.remove(); setKbTop(null); };
  }, [visible]);
  const measureRoot = () => rootRef.current?.measureInWindow((_x: number, y: number, _w: number, h: number) => setRoot({ y, h }));
  const rootH = root?.h ?? height;
  const overlap = kbTop === null || root === null ? 0 : Math.max(0, root.y + root.h - kbTop);
  const maxHeight = Math.max(0, (rootH - overlap - insets.top) * layout.sheetMaxHeightRatio);
  return (
    // Android edge-to-edge: лист рисуется на весь экран (иначе под затемнением видна панель вкладок),
    // отступ снизу даёт insets.bottom (при открытой клавиатуре — её высота)
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose} statusBarTranslucent navigationBarTranslucent>
      <View
        ref={rootRef}
        onLayout={measureRoot}
        style={[StyleSheet.absoluteFill, { backgroundColor: colors.overlay, paddingBottom: overlap }]}
      >
        <Pressable accessibilityLabel="Закрыть" accessibilityRole="button" style={{ flex: 1 }} onPress={onClose} />
        <View
          style={[
            styles.sheet,
            {
              backgroundColor: colors.surface,
              borderTopLeftRadius: radii.xl,
              borderTopRightRadius: radii.xl,
              maxHeight,
              paddingBottom: overlap > 0 ? 0 : insets.bottom,
            },
          ]}
        >
          <View style={{ alignItems: 'center', paddingTop: spacing.sm }}>
            <View style={{ width: sizes.sheetHandleW, height: sizes.sheetHandleH, borderRadius: radii.full, backgroundColor: colors.textDisabled }} />
          </View>
          {title ? (
            <Txt variant="title3" style={{ paddingHorizontal: spacing.lg, paddingTop: spacing.md }} accessibilityRole="header">{title}</Txt>
          ) : null}
          <ScrollView
            keyboardShouldPersistTaps="handled"
            contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}
          >
            {children}
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

// Тост над панелью вкладок: инверсия, исчезает через 4 с, с действием — через 8 с (docs/design.md, 10.14).
type ToastState = { id: number; text: string; action?: { label: string; onPress: () => void } } | null;
type ToastCtx = { show: (text: string, action?: { label: string; onPress: () => void }) => void };
const ToastContext = createContext<ToastCtx | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<ToastState>(null);
  const opacity = useRef(new Animated.Value(0)).current;
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const show = useCallback((text: string, action?: { label: string; onPress: () => void }) => {
    if (timer.current) clearTimeout(timer.current);
    setToast({ id: Date.now(), text, action });
    Animated.timing(opacity, { toValue: 1, duration: 150, useNativeDriver: true }).start();
    timer.current = setTimeout(() => {
      Animated.timing(opacity, { toValue: 0, duration: 150, useNativeDriver: true }).start(() => setToast(null));
    }, action ? 8000 : 4000);
  }, [opacity]);

  const value = useMemo(() => ({ show }), [show]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      {toast ? <ToastView toast={toast} opacity={opacity} /> : null}
    </ToastContext.Provider>
  );
}

function ToastView({ toast, opacity }: { toast: NonNullable<ToastState>; opacity: Animated.Value }) {
  const { colors, radii, spacing } = useTheme();
  return (
    <Animated.View
      pointerEvents="box-none"
      style={[styles.toastWrap, { opacity }]}
    >
      <View
        accessibilityLiveRegion="polite"
        style={{
          backgroundColor: colors.textPrimary,
          borderRadius: radii.md,
          padding: spacing.md,
          flexDirection: 'row',
          alignItems: 'center',
          gap: spacing.md,
        }}
      >
        <Txt variant="subhead" style={{ color: colors.bg, flex: 1 }}>{toast.text}</Txt>
        {toast.action ? (
          <Pressable accessibilityRole="button" onPress={toast.action.onPress} hitSlop={sp.md}>
            <Txt variant="buttonS" style={{ color: colors.primary }}>{toast.action.label}</Txt>
          </Pressable>
        ) : null}
      </View>
    </Animated.View>
  );
}

export function useToast(): ToastCtx {
  const v = useContext(ToastContext);
  if (!v) throw new Error('useToast вне ToastProvider');
  return v;
}

// Пустое состояние: иконка 32 в круге 72 primarySoft, заголовок title3, текст subhead (docs/design.md, 10.16).
export function EmptyState({ title, body, action, onAction }: { title: string; body?: string; action?: string; onAction?: () => void }) {
  const { colors, spacing } = useTheme();
  return (
    <View style={{ alignItems: 'center', paddingVertical: spacing['3xl'], gap: spacing.md, paddingHorizontal: spacing.lg }}>
      <View style={{ width: sizes.avatarLg, height: sizes.avatarLg, borderRadius: sizes.avatarLg / 2, backgroundColor: colors.primarySoft, alignItems: 'center', justifyContent: 'center' }}>
        <Inbox size={iconSize.xl} color={colors.onPrimarySoft} />
      </View>
      <Txt variant="title3" align="center">{title}</Txt>
      {body ? <Txt variant="subhead" tone="secondary" align="center">{body}</Txt> : null}
      {action && onAction ? <Button title={action} onPress={onAction} size="M" variant="primary" /> : null}
    </View>
  );
}

// Ошибка: круг dangerSoft, код ошибки footnote (docs/design.md, 10.16).
export function ErrorState({ title, body, code, onRetry }: { title: string; body?: string; code?: string; onRetry?: () => void }) {
  const { colors, spacing } = useTheme();
  return (
    <View style={{ alignItems: 'center', paddingVertical: spacing['3xl'], gap: spacing.md, paddingHorizontal: spacing.lg }}>
      <View style={{ width: sizes.avatarLg, height: sizes.avatarLg, borderRadius: sizes.avatarLg / 2, backgroundColor: colors.dangerSoft, alignItems: 'center', justifyContent: 'center' }}>
        <CircleAlert size={iconSize.xl} color={colors.onDangerSoft} />
      </View>
      <Txt variant="title3" align="center">{title}</Txt>
      {body ? <Txt variant="subhead" tone="secondary" align="center">{body}</Txt> : null}
      {code ? <Txt variant="footnote" tone="tertiary">Код: {code}</Txt> : null}
      {onRetry ? <Button title="Повторить" onPress={onRetry} size="M" /> : null}
    </View>
  );
}

// Скелетон: серые блоки surfaceAlt с мерцанием; при «Уменьшении движения» — без мерцания.
export function Skeleton({ height = 16, width = '100%', radius }: { height?: number; width?: number | string; radius?: number }) {
  const { colors, radii } = useTheme();
  const opacity = useRef(new Animated.Value(0.5)).current;
  const [reduce, setReduce] = useState(false);
  useEffect(() => {
    AccessibilityInfo.isReduceMotionEnabled().then(setReduce).catch(() => undefined);
    if (reduce) return;
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(opacity, { toValue: 1, duration: 600, useNativeDriver: true }),
        Animated.timing(opacity, { toValue: 0.5, duration: 600, useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [opacity, reduce]);
  return (
    <Animated.View
      accessibilityLabel="Загрузка"
      style={{ height, width: width as ViewStyle['width'], borderRadius: radius ?? radii.sm, backgroundColor: colors.surfaceAlt, opacity: reduce ? 1 : opacity }}
    />
  );
}

// Экран со скроллом и обновлением потягиванием (docs/spec.md, раздел 4.2).
// Боковые поля 16; снизу запас, чтобы последняя карточка не прилипала к панели вкладок;
// на планшете — колонка не шире 640 по центру; поля ввода не уходят под клавиатуру (iOS).
export function ScreenScroll({ children, refreshing, onRefresh, padBottom }: {
  children: ReactNode; refreshing?: boolean; onRefresh?: () => void; padBottom?: number;
}) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <ScrollView
      contentContainerStyle={[contentColumn, { paddingBottom: (padBottom ?? layout.screenBottom) + insets.bottom }]}
      refreshControl={onRefresh ? <RefreshControl refreshing={!!refreshing} onRefresh={onRefresh} tintColor={colors.primary} /> : undefined}
      showsVerticalScrollIndicator={false}
      keyboardShouldPersistTaps="handled"
      automaticallyAdjustKeyboardInsets
    >
      {children}
    </ScrollView>
  );
}

/** Поведение KeyboardAvoidingView: padding на обеих платформах — в Expo SDK 58 Android рисуется edge-to-edge,
 *  окно под клавиатуру не сжимается, а 'height' на маленьком экране оставлял поле под клавиатурой (QA after, small-android). */
export const KEYBOARD_BEHAVIOR = 'padding' as const;

/**
 * Обёртка экрана с полями ввода: KeyboardAvoidingView с отступом, равным расстоянию от верха окна
 * до экрана (шапка стека, статус-бар), — иначе с behavior=padding низ формы остаётся под клавиатурой на высоту шапки.
 * Автодокрутка поля в фокусе не сделана (BLOCKERS B-4): с открытой клавиатурой форму можно докрутить пальцем до конца.
 */
export function KeyboardScreen({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  const ref = useRef<ComponentRef<typeof View>>(null);
  const [offset, setOffset] = useState(0);
  return (
    <View
      ref={ref}
      style={[{ flex: 1 }, style]}
      onLayout={() => ref.current?.measureInWindow((_x, y) => setOffset(Math.max(0, Math.round(y))))}
    >
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={KEYBOARD_BEHAVIOR} keyboardVerticalOffset={offset}>
        {children}
      </KeyboardAvoidingView>
    </View>
  );
}

/** ScrollView формы внутри KeyboardScreen: нажатия по кнопкам проходят при открытой клавиатуре. */
export function KeyboardScrollView(props: ScrollViewProps) {
  return <ScrollView keyboardShouldPersistTaps="handled" {...props} />;
}

/**
 * Экран-форма без панели вкладок (вход, код, приветствие, согласие): содержимое прокручивается,
 * если не влезает по высоте (маленький телефон, крупный шрифт), а клавиатура не закрывает поле и кнопку.
 * Дети с marginTop: 'auto' прижимаются к низу, когда места хватает.
 */
export function FormScroll({ children, gap, center }: { children: ReactNode; gap?: number; center?: boolean }) {
  return (
    <KeyboardScreen>
      <ScrollView
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
        contentContainerStyle={[
          contentColumn,
          { flexGrow: 1, paddingTop: layout.cardPadding, paddingBottom: layout.cardPadding, gap: gap ?? sp.lg },
          center ? { justifyContent: 'center', alignItems: 'center' } : null,
        ]}
      >
        {children}
      </ScrollView>
    </KeyboardScreen>
  );
}

/** Стиль содержимого экрана: поля 16, на планшете — колонка по центру. Для ScrollView/FlatList экранов. */
export const contentColumn: ViewStyle = {
  paddingHorizontal: layout.screenX,
  paddingTop: layout.screenTop,
  width: '100%',
  maxWidth: layout.maxContentWidth,
  alignSelf: 'center',
};

const styles = StyleSheet.create({
  sheet: { width: '100%', maxWidth: layout.maxContentWidth, alignSelf: 'center' },
  toastWrap: { position: 'absolute', left: layout.screenX, right: layout.screenX, bottom: layout.toastAboveTabBar },
});
