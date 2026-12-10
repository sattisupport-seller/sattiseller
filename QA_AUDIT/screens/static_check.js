// Static UI checks over mobile/src (excluding tests): icon-only Pressables without accessibilityLabel,
// Cyrillic string literals in JSX/code outside i18n files, hard-coded colors.
// Usage: node static_check.js <path-to-mobile/src>
const fs = require('fs');
const path = require('path');
const root = process.argv[2];
const files = [];
(function walk(d) {
  for (const f of fs.readdirSync(d)) {
    const p = path.join(d, f);
    if (fs.statSync(p).isDirectory()) { if (!/__qa__|i18n|__tests__/.test(f)) walk(p); }
    else if (/\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f)) files.push(p);
  }
})(root);
const rel = (p) => path.relative(root, p).replace(/\\/g, '/');
const out = { iconOnlyNoLabel: [], cyrillicLiterals: [], colors: [] };
for (const f of files) {
  const src = fs.readFileSync(f, 'utf8');
  const lines = src.split('\n');
  // 1) <Pressable ...> ... </Pressable> blocks
  const re = /<Pressable\b([\s\S]*?)>([\s\S]*?)<\/Pressable>/g;
  let m;
  while ((m = re.exec(src))) {
    const props = m[1], body = m[2];
    if (/accessibilityLabel|aria-label/.test(props)) continue;
    const hasIcon = /<[A-Z][A-Za-z0-9]*\s+size=\{?/.test(body);
    const hasText = /<Txt\b|<Text\b|\{t\(|title=/.test(body);
    if (hasIcon && !hasText) out.iconOnlyNoLabel.push(`${rel(f)}:${src.slice(0, m.index).split('\n').length}`);
  }
  // 2) Cyrillic literals outside comments
  lines.forEach((l, i) => {
    const code = l.replace(/\/\/.*$/, '').replace(/\/\*.*?\*\//g, '').replace(/\{\/\*.*?\*\/\}/g, '');
    if (/^\s*\*/.test(l)) return;
    const lits = code.match(/(['"`])(?:(?!\1).)*[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі](?:(?!\1).)*\1|>[^<>{}]*[А-Яа-яЁё][^<>{}]*</g);
    if (lits) out.cyrillicLiterals.push(`${rel(f)}:${i + 1}: ${lits.join(' | ').slice(0, 140)}`);
    if (/#[0-9A-Fa-f]{3,8}\b|rgba?\(/.test(code) && !/theme\//.test(rel(f))) out.colors.push(`${rel(f)}:${i + 1}: ${code.trim().slice(0, 120)}`);
  });
}
console.log(JSON.stringify(out, null, 1));
