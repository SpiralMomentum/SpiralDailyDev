import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

const css = readFileSync('src/app/globals.css', 'utf8');

const tokensOf = (selector: string): Record<string, string> => {
  const block = css.match(new RegExp(`${selector.replace(/[[\]"]/g, '\\$&')}\\s*\\{([^}]*)\\}`))![1];
  return Object.fromEntries([...block.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)].map((m) => [m[1], m[2]]));
};

const lum = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a: string, b: string) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

// 글자와 바탕으로 함께 쓰이는 쌍. 모두 4.5:1 이상이어야 한다.
const PAIRS: [string, string][] = [
  ['ink', 'bg'],
  ['ink', 'surface'],
  ['ink-soft', 'bg'],
  ['ink-soft', 'surface'],
  ['accent', 'surface'],
  ['accent', 'bg'],
  ['accent-ink', 'accent'],
  ['tile-ink', 'tile'],
  ['done-ink', 'done'],
  ['good', 'surface'],
  ['bad', 'surface'],
];

for (const [name, selector] of [
  ['pastel', ':root,\n[data-theme="pastel"]'],
  ['large', '[data-theme="large"]'],
] as const) {
  describe(`명도 대비 (${name})`, () => {
    const tokens = tokensOf(selector);
    for (const [fg, bg] of PAIRS) {
      it(`${fg} on ${bg} >= 4.5`, () => {
        expect(ratio(tokens[fg], tokens[bg])).toBeGreaterThanOrEqual(4.5);
      });
    }
  });
}
