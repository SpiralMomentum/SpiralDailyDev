import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

const css = readFileSync('src/app/globals.css', 'utf8');

const tokensOf = (selector: string): Record<string, string> => {
  const escaped = selector
    .split(/\s*,\s*/)
    .map((part) => part.replace(/[[\]"]/g, '\\$&'))
    .join('\\s*,\\s*');
  const block = css.match(new RegExp(`${escaped}\\s*\\{([^}]*)\\}`))![1];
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
  ['pastel', ':root, [data-theme="pastel"]'],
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

describe('기억 격자의 켜진 칸은 색 말고 테두리로도 구분된다 (WCAG 1.4.11)', () => {
  const rule = (sel: string) => css.match(new RegExp(`\\n  ${sel.replace('.', '\\.')}\\s*\\{([^}]*)\\}`))?.[1] ?? '';
  it('.tile-lit 에 별도 border 규칙이 있다', () => {
    expect(rule('.tile-lit')).toMatch(/border:\s*4px solid var\(--lit-line\)/);
  });
  for (const [name, selector, bgToken] of [
    ['pastel', ':root, [data-theme="pastel"]', 'bg'],
    ['large', '[data-theme="large"]', 'bg'],
  ] as const) {
    it(`${name}: --lit-line 이 바탕과 3:1 이상, 안 켜진 타일 면과도 3:1 이상`, () => {
      const t = tokensOf(selector);
      expect(ratio(t['lit-line'], t[bgToken])).toBeGreaterThanOrEqual(3);
      expect(ratio(t['lit-line'], t['tile'])).toBeGreaterThanOrEqual(3);
    });
  }
  it('.tile-done::after 는 탭을 가로채지 않는다', () => {
    const m = css.match(/\.tile-done::after\s*\{([^}]*)\}/)![1];
    expect(m).toMatch(/pointer-events:\s*none/);
    expect(m).toContain('\n    content: "✓";\n    content: "✓" / "";');
  });
});
