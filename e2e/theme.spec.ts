import { expect, test } from '@playwright/test';

test('토글하면 large가 되고, 새로고침해도 첫 페인트부터 large', async ({ page }) => {
  await page.goto('/ko');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'pastel');
  await page.getByRole('button', { name: '가 큰 글씨로 보기' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'large');
  await expect(page.getByRole('button', { name: '기본 화면으로 보기' })).toBeVisible();

  // 첫 프레임이 그려지기 직전(requestAnimationFrame)의 테마를 기록한다.
  await page.addInitScript(() => {
    requestAnimationFrame(() => {
      (window as unknown as { __firstFrameTheme: string }).__firstFrameTheme =
        document.documentElement.dataset.theme ?? '';
    });
  });
  await page.goto('/ko', { waitUntil: 'commit' });
  await page.waitForFunction(() => '__firstFrameTheme' in window);
  expect(await page.evaluate(() => (window as unknown as { __firstFrameTheme: string }).__firstFrameTheme)).toBe('large');
});

test('HUD 안내 글씨: pastel 18px 이상, large 24px 이상', async ({ page }) => {
  const size = () =>
    page.getByTestId('how-to').evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
  await page.goto('/ko/games/brain-puzzle/play?level=1');
  expect(await size()).toBeGreaterThanOrEqual(18);
  await page.getByRole('button', { name: '가 큰 글씨로 보기' }).click();
  expect(await size()).toBeGreaterThanOrEqual(24);
});

test('large 테마에는 transition/animation이 없다', async ({ page }) => {
  await page.goto('/ko/games/brain-puzzle/play?level=1');
  await page.getByRole('button', { name: '가 큰 글씨로 보기' }).click();
  const durations = await page.evaluate(() =>
    Array.from(document.querySelectorAll('*')).map((el) => {
      const s = getComputedStyle(el);
      return `${s.transitionDuration}|${s.animationName}`;
    }),
  );
  for (const d of durations) expect(d).toMatch(/^0s\|none$/);
});
