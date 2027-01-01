import { expect, test, type Page } from '@playwright/test';
import { generateQuestion } from '../src/game/run';
import { solveOneStroke } from '../src/game/puzzles/oneStroke.solver';

const GAMES = ['ice-cream-stack', 'one-stroke'] as const;
const SEED = 7;

async function open(page: Page, game: string, level: number, theme = 'pastel', locale = 'ko') {
  await page.addInitScript((t) => localStorage.setItem('mgp.theme', t), theme);
  await page.goto(`/${locale}/games/${game}/play?level=${level}&seed=${SEED}`);
  await expect(page.locator('[data-hit]').first()).toBeVisible();
}

test('포털에서 새 게임으로 들어가고, 잘못된 level은 그 게임 소개로 돌아간다', async ({ page }) => {
  for (const [game, title] of [['ice-cream-stack', '아이스크림 쌓기'], ['one-stroke', '한붓그리기']] as const) {
    await page.goto('/ko');
    await page.getByRole('link', { name: title }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(title);
    await page.goto(`/ko/games/${game}/play?level=9`);
    await expect(page).toHaveURL(new RegExp(`/ko/games/${game}$`));
  }
});

test('아이스크림: 두 문제를 맞히고 한 번 틀린다', async ({ page }) => {
  await open(page, 'ice-cream-stack', 3);
  for (const i of [0, 1]) {
    const q = generateQuestion(SEED, 3, i, 'ice-cream-stack');
    if (q.kind !== 'iceCream') throw new Error('kind');
    await expect(page.getByTestId('ice-target').locator('[data-scoop]')).toHaveCount(5);
    await expect(page.getByTestId('ice-mine').locator('[data-scoop]')).toHaveCount(0);
    for (const f of q.layers) await page.locator(`[data-flavor="${f}"]`).click();
    await expect(page.getByTestId('hud-correct')).toHaveText(String(i + 1));
  }
  const q = generateQuestion(SEED, 3, 2, 'ice-cream-stack');
  if (q.kind !== 'iceCream') throw new Error('kind');
  await page.locator(`[data-flavor="${q.choices.find((f) => f !== q.layers[0])}"]`).click();
  await expect(page.getByTestId('hud-lives')).toHaveText('기회 2번 남음');
});

test('한붓그리기: 마우스로 빠르게 끌어서 5단계를 푼다', async ({ page }) => {
  await open(page, 'one-stroke', 5);
  const q = generateQuestion(SEED, 5, 0, 'one-stroke');
  if (q.kind !== 'oneStroke') throw new Error('kind');
  for (const [i, n] of solveOneStroke(q).entries()) {
    const b = (await page.locator(`[data-node="${n}"]`).boundingBox())!;
    await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
    if (i === 0) await page.mouse.down();
  }
  await page.mouse.up();
  await expect(page.getByTestId('hud-correct')).toHaveText('1');
});

test('결과 화면은 같은 게임의 소개로 돌아가고 기록은 게임별로 저장된다', async ({ page }) => {
  await page.clock.install();
  await open(page, 'one-stroke', 1);
  await expect(async () => {
    await page.clock.runFor(500);
    expect(parseInt((await page.getByTestId('hud-time').textContent())!)).toBeLessThan(60);
  }).toPass();
  await page.clock.fastForward(60_001);
  await expect(page.getByRole('link', { name: '다른 난이도 고르기' })).toHaveAttribute('href', '/ko/games/one-stroke');
  const data = JSON.parse((await page.evaluate(() => localStorage.getItem('mgp.v2')))!);
  expect(data.otherGames['one-stroke'].lastByLevel['1']).toBe(0);
  expect(data.lastByLevel).toEqual({});
});

for (const viewport of [{ width: 320, height: 568 }, { width: 390, height: 844 }, { width: 844, height: 390 }, { width: 1280, height: 800 }]) {
  test.describe(`${viewport.width}x${viewport.height}`, () => {
    test.use({ viewport });
    for (const game of GAMES) {
      for (const theme of ['pastel', 'large']) {
        test(`${game} ${theme}: 조작 요소가 48px 이상이고 겹치지 않으며 화면 안에 있다`, async ({ page }) => {
          for (const [locale, level] of [['ko', 1], ['en', 5], ['zh', 5]] as const) {
            await open(page, game, level, theme, locale);
            const boxes = await page.locator('[data-hit]').evaluateAll((els) =>
              els.map((el) => {
                const r = el.getBoundingClientRect();
                return { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height };
              }),
            );
            for (const [i, a] of boxes.entries()) {
              expect(a.w).toBeGreaterThanOrEqual(47.99);
              expect(a.h).toBeGreaterThanOrEqual(47.99);
              expect(a.x).toBeGreaterThanOrEqual(0);
              expect(a.x + a.w).toBeLessThanOrEqual(viewport.width);
              // 가로로 눕힌 휴대폰은 세로 스크롤을 허용한다.
              if (viewport.height > 500) expect(a.y + a.h, `${locale} L${level}`).toBeLessThanOrEqual(viewport.height);
              for (const b of boxes.slice(i + 1)) {
                const overlap = a.x < b.x + b.w - 0.01 && b.x < a.x + a.w - 0.01 && a.y < b.y + b.h - 0.01 && b.y < a.y + a.h - 0.01;
                expect(overlap, `${locale} L${level}`).toBe(false);
              }
            }
            expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width);
          }
        });
      }
    }
  });
}
