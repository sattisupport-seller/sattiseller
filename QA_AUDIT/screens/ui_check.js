// QA mobile UI audit (Expo web approximation). Usage:
//   node ui_check.js [viewportKey ...]      (default: all)
// Env: BASE (default http://localhost:8091), STATE (storageState json after demo login; created if missing)
// Writes PNGs to QA_AUDIT/screens/<viewport>/<screen>.png and results to QA_AUDIT/screens/results_<viewport>.json
const path = require('path');
const fs = require('fs');
const PW = process.env.PW_PATH || 'C:/Users/user/AppData/Local/npm-cache/_npx/e41f203b7505f1fb/node_modules/playwright';
const { chromium } = require(PW);

const BASE = process.env.BASE || 'http://localhost:8091';
const OUT = __dirname;
const STATE = process.env.STATE || path.join(OUT, '..', '..', '..', 'state_tmp.json');
const PRODUCT = process.env.PRODUCT_ID || 'dc47de4d3c4a78aa5bdb18eaccb84488'; // long-name product (stress)
const ORDER = process.env.ORDER_ID || '3fafe42e7a9e0b501cbb1d708f6b4741'; // order with 999 999 999 ₸ item (stress)

const VIEWPORTS = {
  se_375x667: { width: 375, height: 667, dsf: 2 },
  iphone15_393x852: { width: 393, height: 852, dsf: 3 },
  promax_430x932: { width: 430, height: 932, dsf: 3, core: true },
  android_360x640: { width: 360, height: 640, dsf: 3 },
  tablet_768x1024: { width: 768, height: 1024, dsf: 2, core: true },
  dark_393x852: { width: 393, height: 852, dsf: 3, dark: true, core: true },
  largetext_375x667: { width: 375, height: 667, dsf: 2, fontScale: 1.3, core: true },
};
// secondary viewports: key screens only (time budget on a shared 7.7 GB machine)
const CORE = ['welcome', 'login', 'overview', 'overview_period_calendar', 'products', 'product_card', 'product_cost_form',
  'product_cost_datepicker', 'orders', 'order_card', 'stock', 'assistant', 'profile', 'profile_theme_sheet', 'profit',
  'settings_tax_on', 'settings_expenses', 'settings_expenses_datepicker', 'settings_delete_account', 'paywall',
  'settings_kaspi_pay', 'quick_cost', 'settings_notifications'];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------- in-page checks ----------
function pageChecks(opts) {
  const W = innerWidth, H = innerHeight;
  const res = { overflowX: false, scrollW: document.documentElement.scrollWidth, offscreen: [], truncated: [], small: [], overlaps: [] };
  res.overflowX = document.documentElement.scrollWidth > W + 1 || document.body.scrollWidth > W + 1;
  const visible = (el) => {
    const s = getComputedStyle(el);
    if (s.visibility === 'hidden' || s.display === 'none' || Number(s.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const inHScroll = (el) => {
    for (let p = el.parentElement; p; p = p.parentElement) {
      const s = getComputedStyle(p);
      if ((s.overflowX === 'auto' || s.overflowX === 'scroll') && p.scrollWidth > p.clientWidth + 1) return true;
    }
    return false;
  };
  // top layer = last modal root if any (RN-web Modal renders into a portal at body end)
  const textEls = [...document.querySelectorAll('div,span,a,button,input,textarea')].filter((el) => {
    if (!visible(el)) return false;
    return [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
  });
  for (const el of textEls) {
    const r = el.getBoundingClientRect();
    const txt = el.textContent.trim().slice(0, 80);
    if (r.bottom < 0 || r.top > H) continue;
    if ((r.right > W + 1 || r.left < -1) && !inHScroll(el)) res.offscreen.push({ txt, l: Math.round(r.left), r: Math.round(r.right) });
    const s = getComputedStyle(el);
    const clipped = (el.scrollWidth > el.clientWidth + 1 && (s.overflow === 'hidden' || s.overflowX === 'hidden' || s.textOverflow === 'ellipsis'))
      || (el.scrollHeight > el.clientHeight + 2 && (s.overflow === 'hidden' || s.overflowY === 'hidden') && (s.webkitLineClamp && s.webkitLineClamp !== 'none'));
    if (clipped) res.truncated.push({ txt, money: /\d[\d\s ]*\s?₸|\d+[.,]?\d*%/.test(txt), sw: el.scrollWidth, cw: el.clientWidth, sh: el.scrollHeight, ch: el.clientHeight });
  }
  // touch targets
  const clickables = [...document.querySelectorAll('[role=button],[role=link],[role=tab],[role=switch],[role=checkbox],[role=radio],button,a[href],input,textarea,[tabindex="0"]')]
    .filter((el) => visible(el));
  for (const el of clickables) {
    const r = el.getBoundingClientRect();
    if (r.bottom < 0 || r.top > H || r.right < 0 || r.left > W) continue;
    if (r.width < 43.5 || r.height < 43.5) {
      // inline text link inside a paragraph is reported separately (lower severity)
      res.small.push({ label: (el.getAttribute('aria-label') || el.textContent || el.getAttribute('placeholder') || '').trim().slice(0, 60), w: Math.round(r.width), h: Math.round(r.height), role: el.getAttribute('role') || el.tagName.toLowerCase() });
    }
  }
  // overlaps between leaf text elements (both visible, neither contains the other), only within viewport
  // only elements that are on top at their own centre (skip content under modal backdrop / tab bar)
  // and not line-clamped (a Range over clamped text includes the hidden lines → false overlaps)
  const leaves = textEls.filter((el) => {
    const r = el.getBoundingClientRect();
    if (!(r.top >= 0 && r.bottom <= H && r.left >= 0 && r.right <= W)) return false;
    if (el.scrollHeight > el.clientHeight + 2) return false;
    const t = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return !!t && (el.contains(t) || t.contains(el));
  }).slice(0, 400);
  const rects = leaves.map((el) => {
    // shrink to actual glyph box using a Range (div width can be wider than text)
    const rg = document.createRange(); rg.selectNodeContents(el); const rr = rg.getBoundingClientRect();
    return { el, r: rr };
  });
  for (let i = 0; i < rects.length; i++) for (let j = i + 1; j < rects.length; j++) {
    const a = rects[i], b = rects[j];
    if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
    const ix = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
    const iy = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
    if (ix > 3 && iy > 3) {
      // ignore if one is hidden behind an opaque layer (e.g. modal backdrop): check topmost element at the intersection
      const cx = Math.max(a.r.left, b.r.left) + ix / 2, cy = Math.max(a.r.top, b.r.top) + iy / 2;
      const top = document.elementFromPoint(cx, cy);
      const aTop = top && (a.el.contains(top) || top.contains(a.el));
      const bTop = top && (b.el.contains(top) || top.contains(b.el));
      if (aTop || bTop) res.overlaps.push({ a: a.el.textContent.trim().slice(0, 40), b: b.el.textContent.trim().slice(0, 40), ix: Math.round(ix), iy: Math.round(iy) });
    }
  }
  res.small = res.small.slice(0, 40); res.truncated = res.truncated.slice(0, 40); res.overlaps = res.overlaps.slice(0, 20); res.offscreen = res.offscreen.slice(0, 20);
  return res;
}

// Scroll the main vertical scroller to the end; report whether the last text element is visible and not covered (e.g. by tab bar)
function scrollEndCheck() {
  const H = innerHeight;
  const scrollers = [...document.querySelectorAll('div')].filter((d) => {
    const s = getComputedStyle(d);
    return (s.overflowY === 'auto' || s.overflowY === 'scroll') && d.scrollHeight > d.clientHeight + 4 && d.getBoundingClientRect().height > 100;
  });
  if (!scrollers.length) return { scrollable: false };
  // prefer the topmost (last in DOM order = modal) largest
  const sc = scrollers.sort((a, b) => b.clientHeight - a.clientHeight)[0];
  sc.scrollTop = sc.scrollHeight;
  return { scrollable: true, height: sc.scrollHeight, client: sc.clientHeight };
}
function lastItemCheck() {
  const H = innerHeight;
  const scrollers = [...document.querySelectorAll('div')].filter((d) => {
    const s = getComputedStyle(d);
    return (s.overflowY === 'auto' || s.overflowY === 'scroll') && d.scrollHeight > d.clientHeight + 4 && d.getBoundingClientRect().height > 100;
  });
  if (!scrollers.length) return null;
  const sc = scrollers.sort((a, b) => b.clientHeight - a.clientHeight)[0];
  const atEnd = Math.abs(sc.scrollTop + sc.clientHeight - sc.scrollHeight) < 3;
  const texts = [...sc.querySelectorAll('div,span')].filter((el) => [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()));
  let last = null, lastBottom = -1;
  for (const el of texts) { const r = el.getBoundingClientRect(); if (r.height > 0 && r.bottom > lastBottom) { lastBottom = r.bottom; last = el; } }
  if (!last) return { atEnd };
  const r = last.getBoundingClientRect();
  const cy = Math.min(r.bottom - 2, H - 1), cx = r.left + Math.min(r.width / 2, 20);
  const top = document.elementFromPoint(cx, cy);
  const covered = !(top && (last.contains(top) || top.contains(last) || last === top));
  return { atEnd, lastText: last.textContent.trim().slice(0, 50), lastBottom: Math.round(r.bottom), viewportH: H, covered, coveredBy: covered && top ? (top.getAttribute('aria-label') || top.textContent || top.tagName).trim().slice(0, 40) : null };
}

// Approximate OS font scale: multiply computed font-size/line-height of text nodes (ignores maxFontSizeMultiplier caps!)
function applyFontScale(k) {
  if (window.__fs) return;
  window.__fs = true;
  const apply = () => {
    for (const el of document.querySelectorAll('div,span,input,textarea')) {
      if (el.dataset.fs) continue;
      if (![...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) && el.tagName !== 'INPUT' && el.tagName !== 'TEXTAREA') continue;
      const s = getComputedStyle(el);
      const f = parseFloat(s.fontSize); const lh = parseFloat(s.lineHeight);
      el.style.fontSize = f * k + 'px';
      if (!isNaN(lh)) el.style.lineHeight = lh * k + 'px';
      el.dataset.fs = '1';
    }
  };
  apply();
  new MutationObserver(apply).observe(document.body, { childList: true, subtree: true });
}

// ---------- helpers ----------
async function settle(page, ms = 1200) {
  // networkidle never settles reliably with Metro; wait until no skeleton/spinner, max 8 s
  try {
    await page.waitForFunction(() => document.body && document.body.innerText.trim().length > 20 && !document.querySelector('[aria-busy=true]'), null, { timeout: 8000 });
  } catch {}
  await sleep(ms);
}
async function go(page, route, vp) {
  await page.goto(BASE + route, { waitUntil: 'domcontentloaded' });
  await settle(page, 1800);
  if (vp.fontScale) await page.evaluate(applyFontScale, vp.fontScale);
  await sleep(300);
}
const btn = (page, name) => page.getByRole('button', { name, exact: false }).last();

async function shot(page, vpKey, name) {
  const dir = path.join(OUT, vpKey);
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, name + '.png');
  await page.screenshot({ path: file, scale: 'css' });
  return path.relative(path.join(OUT, '..'), file).replace(/\\/g, '/');
}

// ---------- screen list ----------
const SCREENS = [
  { name: 'welcome', route: '/welcome', anon: true },
  { name: 'login', route: '/login', anon: true, input: 'input' },
  { name: 'overview', route: '/' },
  { name: 'overview_period_calendar', route: '/', calendar: true },
  { name: 'products', route: '/products' },
  { name: 'product_card', route: `/product/${PRODUCT}` },
  { name: 'product_cost_form', route: `/product/cost/${PRODUCT}`, form: 'cost' },
  { name: 'product_cost_datepicker', route: `/product/cost/${PRODUCT}`, open: async (p) => { await p.getByRole('radio', { name: 'Выбрать дату' }).click(); await sleep(400); await p.getByTestId('cost-date').click(); } },
  { name: 'orders', route: '/orders' },
  { name: 'orders_filter_returns', route: '/orders', open: async (p) => p.getByText('Возвраты', { exact: true }).first().click() },
  { name: 'order_card', route: `/order/${ORDER}` },
  { name: 'stock', route: '/stock' },
  { name: 'assistant', route: '/', open: async (p) => { await p.getByRole('tab', { name: /Помощник/ }).click().catch(() => p.getByText('Помощник', { exact: true }).last().click()); await sleep(1500); } },
  { name: 'profile', route: '/profile' },
  { name: 'profile_theme_sheet', route: '/profile', open: async (p) => p.getByText('Тема', { exact: true }).first().click() },
  { name: 'profit', route: '/profit' },
  { name: 'profit_export', route: '/profit', open: async (p) => p.getByText('Выгрузить в Excel').first().click() },
  { name: 'profile_download_data', route: '/profile', open: async (p) => p.getByText('Скачать мои данные').first().click() },
  { name: 'settings_kaspi', route: '/settings/kaspi' },
  { name: 'settings_kaspi_pay', route: '/settings/kaspi-pay' },
  { name: 'settings_tax', route: '/settings/tax', input: 'input' },
  { name: 'settings_tax_on', route: '/settings/tax', open: async (p) => p.getByRole('switch').last().click() },
  { name: 'settings_expenses', route: '/settings/expenses', form: 'expenses' },
  { name: 'settings_expenses_datepicker', route: '/settings/expenses', open: async (p) => p.getByRole('button', { name: /^С:/ }).first().click() },
  { name: 'settings_commissions', route: '/settings/commissions' },
  { name: 'settings_notifications', route: '/settings/notifications' },
  { name: 'settings_how_profit', route: '/settings/how-profit' },
  { name: 'settings_delete_account', route: '/settings/delete-account', input: 'input' },
  { name: 'paywall', route: '/paywall' },
  { name: 'subscription_ended', route: '/subscription-ended' },
  { name: 'catalog', route: '/catalog' },
  { name: 'import', route: '/import' },
  { name: 'quick_cost', route: '/quick-cost' },
  { name: 'shop_setup', route: '/shop-setup' },
  { name: 'account_blocked', route: '/account-blocked' },
  { name: 'account_deactivated', route: '/account-deactivated' },
  { name: 'update_required', route: '/update-required' },
  { name: 'terms_consent', route: '/terms-consent' },
];

// ---------- calendar scenario (Обзор → Период) ----------
async function calendarScenario(page, vpKey, vp, out) {
  const r = { steps: [] };
  const ok = (name, pass, detail) => r.steps.push({ name, pass, detail });
  await page.getByRole('button', { name: 'Период', exact: true }).last().click();
  await sleep(900);
  if (vp.fontScale) await page.evaluate(applyFontScale, vp.fontScale);
  const cal = page.getByTestId('period-calendar');
  ok('sheet opens', await cal.isVisible());
  out.shots.push(await shot(page, vpKey, 'overview_period_calendar'));
  const info = await page.evaluate(() => {
    const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Almaty' }).format(new Date());
    const cal = document.querySelector('[data-testid=period-calendar]');
    const header = cal.querySelector('[role=heading]')?.textContent;
    const days = [...cal.querySelectorAll('[role=button]')].filter((b) => /^\d+ /.test(b.getAttribute('aria-label') || ''));
    const dis = days.filter((d) => d.getAttribute('aria-disabled') === 'true').map((d) => d.getAttribute('aria-label'));
    const rows = cal.children.length - 2;
    const applyBtn = [...document.querySelectorAll('[role=button]')].find((b) => b.textContent.trim() === 'Применить');
    const ar = applyBtn?.getBoundingClientRect();
    const cr = cal.getBoundingClientRect();
    // today cell border
    const d = Number(today.slice(8));
    const todayCell = days.find((b) => b.textContent.trim() === String(d));
    const inner = todayCell?.firstElementChild; const bw = inner ? getComputedStyle(inner).borderTopWidth : null;
    const cellR = days[0]?.getBoundingClientRect();
    return { today, header, dayCount: days.length, disabled: dis, rows, applyBottom: ar ? Math.round(ar.bottom) : null, applyVisible: ar ? ar.bottom <= innerHeight && ar.top >= 0 : false, calTop: Math.round(cr.top), H: innerHeight, todayBorder: bw, cellW: cellR && Math.round(cellR.width), cellH: cellR && Math.round(cellR.height) };
  });
  r.info = info;
  ok('header shows current month', /Декабрь 2026/.test(info.header || ''), info.header);
  ok('future days disabled (Dec 11–31)', info.disabled.length === 31 - Number(info.today.slice(8)), info.disabled.length);
  ok('today has outline', info.todayBorder === '1px', info.todayBorder);
  ok('day cells >= 44x44', info.cellW >= 44 && info.cellH >= 44, `${info.cellW}x${info.cellH}`);
  ok('Apply button visible without scroll', info.applyVisible, `applyBottom=${info.applyBottom} H=${info.H}`);
  const nextDisabled = await page.getByRole('button', { name: 'Следующий месяц' }).last().getAttribute('aria-disabled');
  ok('next month disabled at current month', nextDisabled === 'true', nextDisabled);
  // range backwards: pick Dec 8 then Dec 3 → 3–8 декабря
  await page.getByRole('button', { name: '8 декабря 2026', exact: true }).click();
  await sleep(200);
  await page.getByRole('button', { name: '3 декабря 2026', exact: true }).click();
  await sleep(300);
  const lbl1 = await page.evaluate(() => [...document.querySelectorAll('div')].map((d) => d.textContent).find((t) => /^\d+–\d+ декабря 2026$/.test(t || '')));
  ok('range picked backwards normalises', lbl1 === '3–8 декабря 2026', lbl1);
  out.shots.push(await shot(page, vpKey, 'overview_period_range_backwards'));
  // third tap starts a new range; go to previous month (forward range across months)
  await page.getByRole('button', { name: 'Предыдущий месяц' }).last().click();
  await sleep(200);
  await page.getByRole('button', { name: '25 ноября 2026', exact: true }).click();
  await page.getByRole('button', { name: 'Следующий месяц' }).last().click();
  await sleep(200);
  await page.getByRole('button', { name: '2 декабря 2026', exact: true }).click();
  await sleep(300);
  const lbl2 = await page.evaluate(() => [...document.querySelectorAll('div')].map((d) => d.textContent).find((t) => /ноября – .*декабря 2026$/.test(t || '')));
  ok('cross-month forward range label', lbl2 === '25 ноября – 2 декабря 2026', lbl2);
  // clicking disabled future day must not change anything
  const fut = page.getByRole('button', { name: '20 декабря 2026', exact: true });
  await fut.click({ force: true, timeout: 2000 }).catch(() => {});
  await sleep(200);
  const lbl3 = await page.evaluate(() => [...document.querySelectorAll('div')].map((d) => d.textContent).find((t) => /ноября – .*декабря 2026$/.test(t || '')));
  ok('future day tap ignored', lbl3 === '25 ноября – 2 декабря 2026', lbl3);
  // 6-week month: March 2026 (starts Sunday, 31 days)
  for (let i = 0; i < 9; i++) { await page.getByRole('button', { name: 'Предыдущий месяц' }).last().click(); await sleep(80); }
  await sleep(300);
  const six = await page.evaluate(() => {
    const cal = document.querySelector('[data-testid=period-calendar]');
    const header = cal.querySelector('[role=heading]')?.textContent;
    const applyBtn = [...document.querySelectorAll('[role=button]')].find((b) => b.textContent.trim() === 'Применить');
    const ar = applyBtn.getBoundingClientRect();
    return { header, rows: cal.children.length - 2, applyBottom: Math.round(ar.bottom), H: innerHeight, applyVisible: ar.bottom <= innerHeight };
  });
  r.sixWeek = six;
  ok('6-week month renders 6 rows (Март 2026)', six.header === 'Март 2026' && six.rows === 6, `${six.header} rows=${six.rows}`);
  ok('6-week month: Apply visible without scroll', six.applyVisible, `applyBottom=${six.applyBottom} H=${six.H}`);
  out.shots.push(await shot(page, vpKey, 'overview_period_6weeks'));
  // 4-week month: February 2027 can't be reached (future). February 2021 starts Monday, 28 days → 4 full weeks
  // apply the selected range and check period label on Overview
  const apply = page.getByRole('button', { name: 'Применить' }).last();
  await apply.scrollIntoViewIfNeeded();
  await apply.click();
  await settle(page, 1200);
  const periodText = await page.evaluate(() => document.body.innerText.match(/25 нояб.*?2 дек\.?[^\n]*/)?.[0] || null);
  ok('period label on Обзор after apply', !!periodText, periodText);
  out.shots.push(await shot(page, vpKey, 'overview_custom_period'));
  out.calendar = r;
}

async function costFormScenario(page, vpKey, out) {
  const r = {};
  // try submit empty/invalid, then huge amount
  const inputs = page.locator('input');
  r.inputs = await inputs.count();
  const save = page.getByRole('button', { name: /Сохранить/ }).last();
  r.saveDisabledInitially = await save.getAttribute('aria-disabled');
  if (r.inputs > 0) {
    await inputs.first().fill('999999999999');
    await sleep(400);
    r.valueShown = await inputs.first().inputValue();
    out.shots.push(await shot(page, vpKey, 'product_cost_huge_amount'));
    await save.click({ timeout: 3000 }).catch(() => {});
    await sleep(800);
    r.afterSubmitText = (await page.evaluate(() => document.body.innerText)).match(/[^\n]*(Введите|Выберите|больше|слишком|не может|Укажите|ошибк)[^\n]*/gi)?.slice(0, 5) || null;
    out.shots.push(await shot(page, vpKey, 'product_cost_validation'));
  }
  out.costForm = r;
}

async function expensesFormScenario(page, vpKey, out) {
  const r = {};
  const amount = page.locator('input').first();
  await amount.fill('999999999');
  await sleep(300);
  r.amount = await amount.inputValue();
  // from > to: pick From = 10 Dec (default), To = 1 Dec
  const toBtn = page.getByRole('button', { name: /^По:/ }).first();
  await toBtn.click(); await sleep(600);
  await page.getByRole('button', { name: '1 декабря 2026', exact: true }).last().click().catch(() => {});
  await sleep(400);
  const fromBtn = page.getByRole('button', { name: /^С:/ }).first();
  await fromBtn.click(); await sleep(600);
  await page.getByRole('button', { name: '9 декабря 2026', exact: true }).last().click().catch(() => {});
  await sleep(400);
  await page.getByRole('button', { name: 'Сохранить' }).last().click().catch(() => {});
  await sleep(900);
  r.messages = (await page.evaluate(() => document.body.innerText)).match(/[^\n]*(позже|раньше|Введите|Укажите|ошибк|поменяйте)[^\n]*/gi)?.slice(0, 5) || null;
  out.shots.push(await shot(page, vpKey, 'settings_expenses_validation'));
  out.expensesForm = r;
}

// keyboard approximation: focus input, shrink viewport by ~45% (soft keyboard), check focused input is inside viewport
async function keyboardCheck(page, vp) {
  const inp = page.locator('input, textarea').first();
  if (!(await inp.count())) return { skipped: 'no input' };
  await inp.focus().catch(() => {});
  await page.setViewportSize({ width: vp.width, height: Math.round(vp.height * 0.55) });
  await sleep(700);
  const r = await page.evaluate(() => { const a = document.activeElement; if (!a || a === document.body) return null; const b = a.getBoundingClientRect(); return { top: Math.round(b.top), bottom: Math.round(b.bottom), H: innerHeight, visible: b.top >= 0 && b.bottom <= innerHeight }; });
  await page.setViewportSize({ width: vp.width, height: vp.height });
  await sleep(300);
  return r;
}

async function runViewport(browser, vpKey) {
  const vp = VIEWPORTS[vpKey];
  const ctxOpts = { viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: vp.dsf, hasTouch: true, isMobile: vp.width < 700, locale: vp.locale || 'ru-RU', timezoneId: 'Asia/Almaty', colorScheme: vp.dark ? 'dark' : 'light' };
  const results = [];
  const ONLY = process.env.ONLY ? process.env.ONLY.split(',') : null;
  for (const s of SCREENS) {
    if (ONLY && !ONLY.includes(s.name)) continue;
    if (vp.subset && !vp.subset.includes(s.name)) continue;
    if (vp.core && !CORE.includes(s.name)) continue;
    const ctx = await browser.newContext({ ...ctxOpts, storageState: s.anon ? undefined : STATE });
    const page = await ctx.newPage();
    page.setDefaultTimeout(6000);
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e).slice(0, 200)));
    const out = { screen: s.name, viewport: vpKey, shots: [], errors };
    try {
      await go(page, s.route, vp);
      out.finalUrl = page.url().replace(BASE, '');
      if (s.calendar) {
        await calendarScenario(page, vpKey, vp, out);
      } else {
        if (s.open) { await s.open(page); await sleep(900); if (vp.fontScale) await page.evaluate(applyFontScale, vp.fontScale); await sleep(200); }
        out.shots.push(await shot(page, vpKey, s.name));
        out.checks = await page.evaluate(pageChecks, {});
        const sc = await page.evaluate(scrollEndCheck);
        if (sc && sc.scrollable) {
          await sleep(500);
          out.lastItem = await page.evaluate(lastItemCheck);
          out.shots.push(await shot(page, vpKey, s.name + '_bottom'));
          out.checksBottom = await page.evaluate(pageChecks, {});
        }
        if (s.input) out.keyboard = await keyboardCheck(page, vp);
        if (s.form === 'cost') { await go(page, s.route, vp); await costFormScenario(page, vpKey, out); }
        if (s.form === 'expenses') { await go(page, s.route, vp); await expensesFormScenario(page, vpKey, out); }
      }
    } catch (e) {
      out.fatal = String(e).split('\n')[0].slice(0, 300);
      try { out.shots.push(await shot(page, vpKey, s.name + '_ERROR')); } catch {}
    }
    results.push(out);
    console.log(vpKey, s.name, out.fatal ? 'FATAL ' + out.fatal : 'ok', out.finalUrl || '');
    await ctx.close();
  }
  fs.writeFileSync(path.join(OUT, ONLY ? `partial_${vpKey}.json` : `results_${vpKey}.json`), JSON.stringify(results, null, 1));
}

(async () => {
  const browser = await chromium.launch();
  if (!fs.existsSync(STATE)) {
    const ctx = await browser.newContext({ viewport: { width: 393, height: 852 } });
    const p = await ctx.newPage();
    await p.goto(BASE + '/welcome', { waitUntil: 'networkidle' });
    await p.getByText('Попробовать на демо-магазине').click();
    await sleep(5000);
    await ctx.storageState({ path: STATE });
    await ctx.close();
  }
  const keys = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(VIEWPORTS);
  for (const k of keys) await runViewport(browser, k);
  await browser.close();
})();
