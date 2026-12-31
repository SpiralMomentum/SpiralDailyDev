import { expect, test } from '@playwright/test';

test.describe('루트 리다이렉트', () => {
  test.use({ locale: 'ko-KR' });
  test('루트는 기본 언어로 이동', async ({ page }) => {
    await page.goto('/');
    await expect(page).toHaveURL(/\/ko$/);
  });
});

for (const [locale, lang] of [
  ['ko', 'ko'],
  ['en', 'en'],
  ['zh', 'zh'],
]) {
  test(`${locale} 첫 화면`, async ({ page }) => {
    await page.goto(`/${locale}`);
    await expect(page.locator('html')).toHaveAttribute('lang', lang);
    await expect(page.getByRole('link', { name: /.+/ }).first()).toHaveAttribute(
      'href',
      `/${locale}/games/brain-puzzle`,
    );
  });
}
