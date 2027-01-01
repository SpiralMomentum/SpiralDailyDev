import { expect, test } from '@playwright/test';
import { GAME_IDS } from '../src/game/games';

for (const browserLocale of ['ko-KR', 'en-US', 'zh-CN']) {
  test.describe(`루트 리다이렉트 (브라우저 언어 ${browserLocale})`, () => {
    test.use({ locale: browserLocale });
    test('브라우저 언어와 상관없이 한국어로 이동', async ({ page }) => {
      await page.goto('/');
      await expect(page).toHaveURL(/\/ko$/);
    });
  });
}

test('영어 페이지를 방문한 뒤에도 루트는 한국어로 이동', async ({ page }) => {
  await page.goto('/en');
  await page.goto('/');
  await expect(page).toHaveURL(/\/ko$/);
});

for (const [locale, lang] of [
  ['ko', 'ko'],
  ['en', 'en'],
  ['zh', 'zh'],
]) {
  test(`${locale} 첫 화면`, async ({ page }) => {
    await page.goto(`/${locale}`);
    await expect(page.locator('html')).toHaveAttribute('lang', lang);
    for (const game of GAME_IDS) await expect(page.locator(`main a[href="/${locale}/games/${game}"]`)).toBeVisible();
  });
}
