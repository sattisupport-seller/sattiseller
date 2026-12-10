// Токены темы из docs/design.md, разделы 3–5. Значения не вписываются в компоненты напрямую.

export type ColorTokens = {
  bg: string;
  surface: string;
  surfaceAlt: string;
  border: string;
  divider: string;
  borderStrong: string;
  textPrimary: string;
  textSecondary: string;
  textTertiary: string;
  textDisabled: string;
  overlay: string;
  primary: string;
  primaryButton: string;
  primaryPressed: string;
  onPrimary: string;
  primarySoft: string;
  onPrimarySoft: string;
  success: string;
  successSoft: string;
  onSuccessSoft: string;
  danger: string;
  dangerSoft: string;
  onDangerSoft: string;
  warning: string;
  warningSoft: string;
  onWarningSoft: string;
  info: string;
  infoSoft: string;
  onInfoSoft: string;
};

export const lightColors: ColorTokens = {
  bg: '#F5F6FA',
  surface: '#FFFFFF',
  surfaceAlt: '#EEF0F5',
  border: '#E2E5EC',
  divider: '#ECEEF3',
  borderStrong: '#808797',
  textPrimary: '#121826',
  textSecondary: '#4A5162',
  textTertiary: '#646C7E',
  textDisabled: '#A3A9B6',
  overlay: 'rgba(16,24,40,0.40)',
  primary: '#4F46E5',
  primaryButton: '#4F46E5',
  primaryPressed: '#4338CA',
  onPrimary: '#FFFFFF',
  primarySoft: '#EEF0FF',
  onPrimarySoft: '#3730A3',
  success: '#15803D',
  successSoft: '#E7F6EC',
  onSuccessSoft: '#166534',
  danger: '#B91C1C',
  dangerSoft: '#FDECEC',
  onDangerSoft: '#991B1B',
  warning: '#B45309',
  warningSoft: '#FEF3C7',
  onWarningSoft: '#92400E',
  info: '#1D4ED8',
  infoSoft: '#E6EEFF',
  onInfoSoft: '#1E40AF',
};

export const darkColors: ColorTokens = {
  bg: '#0C0F16',
  surface: '#151A24',
  surfaceAlt: '#1D2330',
  border: '#2A3140',
  divider: '#222836',
  borderStrong: '#6B7386',
  textPrimary: '#F2F4F8',
  textSecondary: '#C0C6D2',
  textTertiary: '#9AA2B2',
  textDisabled: '#5B6375',
  overlay: 'rgba(0,0,0,0.60)',
  primary: '#8B93FF',
  primaryButton: '#5B5BF0',
  primaryPressed: '#4B4BD6',
  onPrimary: '#FFFFFF',
  primarySoft: '#23264D',
  onPrimarySoft: '#C7CBFF',
  success: '#4ADE80',
  successSoft: '#12301F',
  onSuccessSoft: '#86EFAC',
  danger: '#F87171',
  dangerSoft: '#3A1717',
  onDangerSoft: '#FCA5A5',
  warning: '#FBBF24',
  warningSoft: '#3A2A0B',
  onWarningSoft: '#FCD34D',
  info: '#7DA2FF',
  infoSoft: '#182644',
  onInfoSoft: '#BFD0FF',
};

// Шкала отступов (docs/design.md, 5.1)
export const spacing = {
  '2xs': 2,
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 20,
  '2xl': 24,
  '3xl': 32,
  '4xl': 40,
} as const;

// Радиусы (docs/design.md, 5.2)
export const radii = {
  xs: 6,
  sm: 10,
  md: 12,
  lg: 16,
  xl: 20,
  full: 9999,
} as const;

// Шрифт Inter (docs/design.md, 4.1). Имена — из @expo-google-fonts/inter.
export const fonts = {
  regular: 'Inter_400Regular',
  medium: 'Inter_500Medium',
  semibold: 'Inter_600SemiBold',
  bold: 'Inter_700Bold',
} as const;

// ---------------------------------------------------------------------------------------------
// Единая система размеров (ветка ui-fixes-autotest). Все размеры в стилях — только отсюда.
// Шаг отступов 4/8/12/16/24/32 (spacing.xs…3xl); 2, 20 и 40 оставлены для мест из docs/design.md.
// ---------------------------------------------------------------------------------------------

// Раскладка экрана (docs/design.md, 5.1)
export const layout = {
  screenX: spacing.lg, // боковые поля экрана — 16
  screenTop: spacing.sm, // от шапки/safe area до содержимого
  screenBottom: spacing['3xl'], // запас под последним элементом прокрутки
  contentBottom: spacing['3xl'] + 48, // экраны без панели вкладок: запас + полоска «домой» / системные кнопки
  cardGap: spacing.md, // между карточками — 12
  sectionGap: spacing['2xl'], // между разделами — 24
  cardPadding: spacing.lg, // внутри карточки — 16
  stickyBarHeight: 52 + spacing.lg * 2, // нижняя панель с кнопкой L: кнопка + поля
  maxContentWidth: 640, // планшет: колонка по центру, а не на всю ширину
  sheetMaxHeightRatio: 0.9, // лист снизу — не выше 90% экрана
  toastAboveTabBar: 96, // тост над панелью вкладок (высота панели ~84 + 12)
} as const;

// Высоты и минимальные размеры элементов (docs/design.md, 5.4 и 10.x)
export const sizes = {
  touch: 44, // минимальная зона нажатия (iOS 44, Android 48 — через hitSlop)
  touchAndroid: 48,
  buttonL: 52,
  buttonM: 48,
  buttonS: 44,
  input: 52,
  inputMultiline: 96,
  search: 44,
  segmented: 44,
  chip: 36,
  badge: 22,
  listRow: 56,
  listRowTwoLine: 72,
  kpiCard: 116,
  avatarSm: 20,
  avatar: 40,
  avatarMd: 48,
  avatarLg: 72,
  sheetHandleW: 36,
  sheetHandleH: 4,
  progress: 4,
  progressThick: 8,
  hairline: 1,
  checkbox: 24,
  codeCell: { w: 48, h: 56 },
  tabBar: 56, // QA-UI-1: отступ 5 + иконка 28 + подпись 14 + отступ 5 + граница 1 и запас (без нижней безопасной зоны)
  chart: 200,
  thumbnail: 72,
  dateField: 168, // поле даты «ГГГГ-ММ-ДД» целиком при шрифте 1,3
  radio: 20,
  chatInputMax: 120, // поле вопроса помощнику растёт до 5 строк
  statCard: 88,
  progressThin: 6,
  welcomeCard: 280, // макет-превью на приветствии (не шире)
  skeletonLine: 20,
  skeletonTitle: 28,
  skeletonRow: 64,
  skeletonCard: 120,
  skeletonTall: 160,
  textAreaLarge: 140,
  textArea: 120,
} as const;

// Размеры иконок Lucide
export const iconSize = {
  xs: 12,
  sm: 16,
  md: 20,
  lg: 24,
  xl: 32,
} as const;

// Зона нажатия вокруг маленьких элементов (hitSlop)
export const hitSlop = {
  sm: 4,
  md: 8,
  lg: 12,
} as const;

// Стили текста (docs/design.md, 4.2): размер / межстрочный / вес / трекинг
export const typography = {
  display: { size: 32, line: 38, weight: 'bold', tracking: -0.5 },
  title1: { size: 28, line: 34, weight: 'bold', tracking: -0.3 },
  title2: { size: 22, line: 28, weight: 'semibold', tracking: -0.2 },
  title3: { size: 18, line: 24, weight: 'semibold', tracking: 0 },
  kpi: { size: 26, line: 32, weight: 'semibold', tracking: -0.3 },
  headline: { size: 16, line: 22, weight: 'semibold', tracking: 0 },
  body: { size: 16, line: 22, weight: 'regular', tracking: 0 },
  bodyMedium: { size: 16, line: 22, weight: 'medium', tracking: 0 },
  subhead: { size: 14, line: 20, weight: 'regular', tracking: 0 },
  subheadMedium: { size: 14, line: 20, weight: 'medium', tracking: 0 },
  footnote: { size: 13, line: 18, weight: 'regular', tracking: 0 },
  footnoteStrong: { size: 13, line: 18, weight: 'semibold', tracking: 0 },
  caption: { size: 12, line: 16, weight: 'medium', tracking: 0 },
  captionStrong: { size: 12, line: 16, weight: 'semibold', tracking: 0 },
  tabLabel: { size: 11, line: 14, weight: 'medium', tracking: 0 },
  buttonL: { size: 16, line: 20, weight: 'semibold', tracking: 0 },
  buttonS: { size: 14, line: 18, weight: 'semibold', tracking: 0 },
} as const;

// Предел системного увеличения шрифта (docs/design.md, 4.3)
export const fontScale = {
  text: 2, // обычный текст — до 2×
  kpi: 1.4, // числа KPI и подписи вкладок — до 1,4×
  tab: 1.4,
  control: 1.6, // текст внутри кнопок, чипов, бейджей и переключателей
} as const;
