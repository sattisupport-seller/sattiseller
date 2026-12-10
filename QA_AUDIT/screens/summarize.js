// Summarise results_<viewport>.json files: node summarize.js [viewport...] [--full]
const fs = require('fs');
const path = require('path');
const args = process.argv.slice(2);
const full = args.includes('--full');
const keys = args.filter((a) => !a.startsWith('--'));
const files = fs.readdirSync(__dirname).filter((f) => /^results_.*\.json$/.test(f)).filter((f) => !keys.length || keys.some((k) => f.includes(k)));
for (const f of files) {
  const rows = JSON.parse(fs.readFileSync(path.join(__dirname, f), 'utf8'));
  console.log('#####', f);
  for (const r of rows) {
    const c = r.checks || {}; const cb = r.checksBottom || {};
    const small = [...(c.small || []), ...(cb.small || [])];
    const uniqSmall = [...new Map(small.map((s) => [s.label + s.w + 'x' + s.h, s])).values()];
    const trunc = [...(c.truncated || []), ...(cb.truncated || [])];
    const line = [r.screen, r.finalUrl,
      r.fatal ? 'FATAL:' + r.fatal.slice(0, 120) : '',
      c.overflowX || cb.overflowX ? `OVERFLOW-X(${c.scrollW})` : '',
      (c.offscreen || []).length ? 'offscreen:' + JSON.stringify(c.offscreen.slice(0, 3)) : '',
      trunc.length ? 'trunc:' + JSON.stringify(trunc.slice(0, full ? 20 : 4).map((t) => (t.money ? '$' : '') + t.txt.slice(0, 40))) : '',
      uniqSmall.length ? 'small:' + JSON.stringify(uniqSmall.slice(0, full ? 30 : 6).map((s) => `${s.label.slice(0, 30)} ${s.w}x${s.h}`)) : '',
      (c.overlaps || []).length || (cb.overlaps || []).length ? 'overlap:' + JSON.stringify([...(c.overlaps || []), ...(cb.overlaps || [])].slice(0, full ? 10 : 3)) : '',
      r.lastItem && (r.lastItem.covered || !r.lastItem.atEnd || r.lastItem.lastBottom > r.lastItem.viewportH) ? 'LAST:' + JSON.stringify(r.lastItem) : '',
      r.keyboard && r.keyboard.visible === false ? 'KB:' + JSON.stringify(r.keyboard) : '',
      r.calendar ? 'CAL:' + r.calendar.steps.filter((s) => !s.pass).map((s) => `${s.name}=${s.detail}`).join('; ') : '',
      r.costForm ? 'COST:' + JSON.stringify(r.costForm) : '',
      r.expensesForm ? 'EXP:' + JSON.stringify(r.expensesForm) : '',
      r.errors && r.errors.length ? 'ERR:' + r.errors.slice(0, 2).join(' / ') : '',
    ].filter(Boolean).join(' | ');
    console.log(line);
  }
}
