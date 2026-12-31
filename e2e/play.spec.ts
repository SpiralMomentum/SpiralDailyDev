import { expect, test } from '@playwright/test';

test('잘못된 level은 소개 페이지로 리다이렉트', async ({ page }) => {
  await page.goto('/ko/games/brain-puzzle/play?level=9');
  await expect(page).toHaveURL(/\/ko\/games\/brain-puzzle$/);
});

test('소개에서 난이도를 고르면 플레이 화면', async ({ page }) => {
  await page.goto('/en/games/brain-puzzle');
  await page.getByRole('link', { name: /Level 5/ }).click();
  await expect(page).toHaveURL(/\/en\/games\/brain-puzzle\/play\?level=5$/);
  await expect(page.getByTestId('hud-correct')).toHaveText('0');
});
