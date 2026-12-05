/**
 * 5.12.2026: сторож безопасных зон iPhone (жалоба владельца: на демо в Expo Go текст и кнопки
 * заходили под часы, антенну и заряд). Шапка в стеке по умолчанию выключена (headerShown: false),
 * поэтому каждый экран обязан одно из двух:
 *   1) быть объявлен в src/app/_layout.tsx с headerShown: true (системная шапка сама даёт отступ);
 *   2) сам отступить сверху: insets.top (useSafeAreaInsets) или SafeAreaView с верхним краем.
 * Экраны с нижней закреплённой панелью (position: 'absolute', bottom: 0) учитывают insets.bottom.
 */
// Типов Node в проекте нет (tsconfig: types = jest) — модули Node через require с узкими типами.
type Dirent = { name: string; isDirectory(): boolean };
const fs: {
  readFileSync(p: string, enc: 'utf8'): string;
  readdirSync(p: string, o: { withFileTypes: true }): Dirent[];
} = require('fs');
const path: { join(...p: string[]): string; resolve(...p: string[]): string } = require('path');

declare const __dirname: string;
const appDir = path.join(__dirname, '..', 'app');
const layout = fs.readFileSync(path.join(appDir, '_layout.tsx'), 'utf8');

// Только индикатор загрузки по центру или переадресация — сверху нечего прятать.
const CENTERED_ONLY = new Set(['index']);

function screens(dir: string, prefix = ''): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    if (e.isDirectory()) return e.name.startsWith('__') ? [] : screens(path.join(dir, e.name), `${prefix}${e.name}/`);
    if (!e.name.endsWith('.tsx') || e.name.startsWith('_') || e.name.includes('.test.')) return [];
    return [`${prefix}${e.name.replace(/\.tsx$/, '')}`];
  });
}

function declaredWithHeader(route: string): boolean {
  const esc = route.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = layout.match(new RegExp(`name="${esc}" options=\\{\\{([^\\n]*)\\}\\} />`));
  return !!m && /headerShown:\s*true/.test(m[1]);
}

function handlesTopInset(src: string): boolean {
  if (/insets\.top/.test(src)) return true;
  const sav = src.match(/<SafeAreaView[^>]*>/g) ?? [];
  // SafeAreaView из react-native-safe-area-context без edges — все края, с edges — нужен 'top'.
  return src.includes("from 'react-native-safe-area-context'") && sav.some((tag) => !/edges=/.test(tag) || /'top'/.test(tag));
}

const all = screens(appDir);

describe('Безопасные зоны iPhone', () => {
  it('экранов найдено достаточно (сторож сам не сломан)', () => {
    expect(all.length).toBeGreaterThan(30);
  });

  it.each(all)('%s: шапка или отступ сверху', (route) => {
    if (CENTERED_ONLY.has(route)) return;
    const src = fs.readFileSync(path.join(appDir, `${route}.tsx`), 'utf8');
    const inTabs = route.startsWith('(tabs)/');  // вкладки без шапки — обязаны сами брать insets.top
    const ok = (!inTabs && declaredWithHeader(route)) || handlesTopInset(src);
    if (!ok) throw new Error(`${route}: нет шапки в _layout.tsx (headerShown: true) и нет insets.top / SafeAreaView с 'top'`);
  });

  it.each(all)('%s: нижняя закреплённая панель над полоской «домой»', (route) => {
    const src = fs.readFileSync(path.join(appDir, `${route}.tsx`), 'utf8');
    const bars = src.match(/position: 'absolute', left: 0, right: 0, bottom: 0[^}]*/g) ?? [];
    for (const bar of bars) expect(bar).toMatch(/insets\.bottom/);
  });
});
