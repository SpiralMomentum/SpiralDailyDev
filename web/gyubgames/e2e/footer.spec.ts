import { expect, test } from '@playwright/test';

test.use({ viewport: { width: 320, height: 568 } });

for (const [theme, minFont] of [['pastel', 18], ['large', 22]] as const) {
  for (const path of ['/ko', '/ko/games/brain-puzzle', '/ko/games/brain-puzzle/play?level=1', '/ko/privacy']) {
    test(`${theme} ${path}: 푸터 링크는 ${minFont}px 이상, 높이 48px 이상, 가로로 넘치지 않는다`, async ({ page }) => {
      await page.addInitScript((t) => localStorage.setItem('mgp.theme', t), theme);
      await page.goto(path);
      const link = page.locator('footer a');
      await expect(link).toHaveAttribute('href', '/ko/privacy');
      const m = await link.evaluate((el) => {
        const r = el.getBoundingClientRect();
        return { font: parseFloat(getComputedStyle(el).fontSize), h: r.height, l: r.left, r: r.right };
      });
      expect(m.font).toBeGreaterThanOrEqual(minFont);
      expect(m.h).toBeGreaterThanOrEqual(47.99);
      expect(m.l).toBeGreaterThanOrEqual(0);
      expect(m.r).toBeLessThanOrEqual(320);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
    });
  }
}
