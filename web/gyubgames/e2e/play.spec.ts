import { expect, test, type Page } from '@playwright/test';
import { generateQuestion } from '../src/game/run';
import type { DifficultyLevel } from '../src/game/difficulty';
import type { PuzzleKind } from '../src/game/puzzles/types';

test('잘못된 level은 소개 페이지로 리다이렉트', async ({ page }) => {
  await page.goto('/ko/games/brain-puzzle/play?level=9');
  await expect(page).toHaveURL(/\/ko\/games\/brain-puzzle$/);
});

test('소개에서 난이도를 고르면 플레이 화면', async ({ page }) => {
  await page.goto('/en/games/brain-puzzle');
  await expect(page.getByRole('link', { name: /Master/ })).toContainText('1 chance');
  await page.getByRole('link', { name: /Master/ }).click();
  await expect(page).toHaveURL(/\/en\/games\/brain-puzzle\/play\?level=5$/);
  await expect(page.getByTestId('hud-correct')).toHaveText('0');
});

test('ko 소개: 난이도 이름 5개 링크', async ({ page }) => {
  await page.goto('/ko/games/brain-puzzle');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘의 두뇌 운동');
  const names = ['새싹', '산책', '도전', '고수', '달인'];
  for (const [i, name] of names.entries()) {
    await expect(page.getByRole('link', { name: new RegExp(name) })).toHaveAttribute('href', `/ko/games/brain-puzzle/play?level=${i + 1}`);
  }
});

const kindAt = (seed: number, level: DifficultyLevel, i: number): PuzzleKind =>
  generateQuestion(seed, level, i).kind;

/** 처음 3문제가 모두 numberOrder인 seed. */
function findNumberOrderSeed(level: DifficultyLevel): number {
  for (let seed = 1; seed < 5000; seed++) {
    if ([0, 1, 2].every((i) => kindAt(seed, level, i) === 'numberOrder')) return seed;
  }
  throw new Error('seed not found');
}

async function solveNumberOrder(page: Page, seed: number, level: DifficultyLevel, count: number) {
  const hud = page.getByTestId('hud-correct');
  for (let n = 0; n < count; n++) {
    await expect(hud).toHaveText(String(n));
    const q = generateQuestion(seed, level, n);
    if (q.kind !== 'numberOrder') throw new Error('not numberOrder');
    const total = q.tiles.length;
    // 정답 피드백(0.4초)이 끝나 새 문제 타일이 나타날 때까지 기다린다.
    await expect(page.locator('button[data-value]')).toHaveCount(total);
    for (let v = 1; v <= total; v++) {
      await page.locator(`button[data-value="${v}"]`).click();
    }
    await expect(hud).toHaveText(String(n + 1));
  }
}

/** 하이드레이션이 끝나 타이머가 돌기 시작할 때까지 가짜 시계를 조금씩 흘린다. */
async function waitUntilTicking(page: Page) {
  const time = page.getByTestId('hud-time');
  const seconds = async (): Promise<number> => {
    const m = /\d+/.exec((await time.textContent()) ?? '');
    if (!m) throw new Error('HUD time has no number');
    return Number(m[0]);
  };
  const baseline = await seconds(); // 언어와 무관한 숫자만 비교한다
  await expect(async () => {
    await page.clock.runFor(500);
    expect(await seconds()).toBeLessThan(baseline);
  }).toPass({ timeout: 10_000 });
}

const RESULT_TITLE = { ko: '수고하셨어요!', en: 'Nice work!', zh: '辛苦了！' } as const;

test('ko: 난이도 1 선택 → 3문제 정답 → 시간 종료 → 결과', async ({ page }) => {
  const seed = findNumberOrderSeed(1);
  await page.clock.install();
  await page.goto(`/ko/games/brain-puzzle/play?level=1&seed=${seed}`);
  await waitUntilTicking(page);
  await solveNumberOrder(page, seed, 1, 3);
  await page.clock.fastForward(60_001);
  await expect(page.getByTestId('result-score')).toHaveText('3문제');
  await expect(page.getByTestId('result-best')).toHaveText('최고 기록이에요!');
  const stored = await page.evaluate(() => localStorage.getItem('mgp.v2'));
  const data = JSON.parse(stored!);
  expect(data.bestByLevel['1']).toBe(3);
  expect(data.lastByLevel['1']).toBe(3);
});

for (const locale of ['en', 'zh'] as const) {
  test(`${locale}: 결과 화면 문구가 해당 언어로 나온다`, async ({ page }) => {
    await page.clock.install();
    await page.goto(`/${locale}/games/brain-puzzle/play?level=1&seed=${findNumberOrderSeed(1)}`);
    await waitUntilTicking(page);
    await page.clock.fastForward(60_001);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(RESULT_TITLE[locale]);
    await expect(page.getByTestId('result-score')).toHaveText(locale === 'en' ? '0 correct' : '0 题');
  });
}

const THEMES = ['pastel', 'large'] as const;
const KINDS = ['numberOrder', 'memoryGrid', 'shapeMatch', 'traceShape'] as const;
const MARKER = { numberOrder: '[data-value]', memoryGrid: '[data-cell]', shapeMatch: '[data-slot-id]', traceShape: '[data-trace-area]' } as const;

function findSeed(kind: PuzzleKind, level: DifficultyLevel): number {
  for (let seed = 1; seed <= 5000; seed++) if (kindAt(seed, level, 0) === kind) return seed;
  throw new Error(`seed for ${kind} not found`);
}

/** 두 테마 x 퍼즐 4종 x 난이도 3/5를 작은 화면에서 확인한다. */
async function checkFits(page: Page, theme: (typeof THEMES)[number], kind: PuzzleKind, level: DifficultyLevel, height: number) {
  await page.addInitScript((t) => localStorage.setItem('mgp.theme', t), theme);
  await page.goto(`/ko/games/brain-puzzle/play?level=${level}&seed=${findSeed(kind, level)}`);
  await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
  await expect(page.locator(MARKER[kind as (typeof KINDS)[number]]).first()).toBeVisible();
  const hits = page.locator('[data-hit]');
  await expect(hits.first()).toBeVisible();
  const boxes = await hits.evaluateAll((els) =>
    els.map((el) => {
      const r = el.getBoundingClientRect();
      return { x: r.x, y: r.y, w: r.width, h: r.height };
    }),
  );
  expect(boxes.length).toBeGreaterThan(0);
  const tag = `${theme}/${kind}/L${level}/${height}`;
  for (const b of boxes) {
    expect(b.x, tag).toBeGreaterThanOrEqual(0);
    expect(b.x + b.w, tag).toBeLessThanOrEqual(320);
    expect(b.w, tag).toBeGreaterThanOrEqual(47.99);
    expect(b.h, tag).toBeGreaterThanOrEqual(47.99);
    expect(b.y, tag).toBeGreaterThanOrEqual(0);
    expect(b.y + b.h, `${tag} bottom`).toBeLessThanOrEqual(height);
  }
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i];
      const b = boxes[j];
      // 숫자 타일은 원이라 중심 거리로, 나머지는 사각형 겹침으로 본다.
      const overlap =
        kind === 'numberOrder'
          ? Math.hypot(a.x + a.w / 2 - (b.x + b.w / 2), a.y + a.h / 2 - (b.y + b.h / 2)) < Math.min(a.w, b.w) - 0.01
          : a.x < b.x + b.w - 0.01 && b.x < a.x + a.w - 0.01 && a.y < b.y + b.h - 0.01 && b.y < a.y + a.h - 0.01;
      expect(overlap, `${tag} hit ${i} and ${j} overlap`).toBe(false);
    }
  }
  // 상단 바(테마 토글)와 HUD 카드도 가로로 화면 안에 있어야 한다.
  const chrome = await page.locator('header button, ul > li').evaluateAll((els) =>
    els.map((el) => {
      const r = el.getBoundingClientRect();
      return { l: r.left, r: r.right };
    }),
  );
  expect(chrome.length, `${tag} chrome`).toBeGreaterThan(0);
  for (const c of chrome) {
    expect(c.l, `${tag} chrome left`).toBeGreaterThanOrEqual(0);
    expect(c.r, `${tag} chrome right`).toBeLessThanOrEqual(320);
  }
  const scrollW = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(scrollW, `${tag} scrollWidth`).toBeLessThanOrEqual(320);
}

test.describe('320px 화면', () => {
  test.use({ viewport: { width: 320, height: 568 } });
  for (const theme of THEMES) {
    for (const kind of KINDS) {
      for (const level of [3, 4, 5] as const) {
        test(`${theme} ${kind} 레벨 ${level}: 조작 요소가 화면 안에 있고 48px 이상`, async ({ page }) => {
          await checkFits(page, theme, kind, level, 568);
        });
      }
    }
  }
});

test.describe('320x460 짧은 화면의 모양 맞추기', () => {
  test.use({ viewport: { width: 320, height: 460 } });
  for (const theme of THEMES) {
    for (const level of [3, 5] as const) {
      test(`${theme} 레벨 ${level}: 칸과 도형이 모두 화면 안에 보인다`, async ({ page }) => {
        await checkFits(page, theme, 'shapeMatch', level, 460);
        const q = generateQuestion(findSeed('shapeMatch', level), level, 0);
        if (q.kind !== 'shapeMatch') throw new Error('kind');
        await expect(page.locator('[data-hit]')).toHaveCount(q.slots.length + q.items.length);
      });
    }
  }
});

/** 숫자 타일은 원이어야 하고, 실제로 그려진 지름으로 여러 seed의 배치가 겹치지 않아야 한다. */
test.describe('숫자 타일 원형 겹침 검사', () => {
  const widths = [320, 480];
  for (const width of widths) {
    for (const theme of THEMES) {
      for (const level of [1, 2, 3, 4, 5] as const) {
        test(`${theme} ${width}px 레벨 ${level}: 원이고 서로 겹치지 않는다`, async ({ page }) => {
          await page.setViewportSize({ width, height: 900 });
          await page.addInitScript((t) => localStorage.setItem('mgp.theme', t), theme);
          await page.goto(`/ko/games/brain-puzzle/play?level=${level}&seed=${findSeed('numberOrder', level)}`);
          await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
          await expect(page.locator('[data-value]').first()).toBeVisible();
          const m = await page.evaluate(() => {
            const board = document.querySelector('[data-value]')!.parentElement!;
            const b = board.getBoundingClientRect();
            const cs = getComputedStyle(board);
            const inner = b.width - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);
            return {
              inner,
              tiles: [...document.querySelectorAll('[data-value]')].map((el) => {
                const r = el.getBoundingClientRect();
                const tcs = getComputedStyle(el);
                return { w: r.width, h: r.height, radius: tcs.borderTopLeftRadius };
              }),
            };
          });
          for (const t of m.tiles) {
            expect(t.w).toBeCloseTo(t.h, 1);
            // 지름 이상의 반지름(px)이거나 50% 이상이면 원이다.
            const r = t.radius.endsWith('%') ? (parseFloat(t.radius) / 100) * t.w : parseFloat(t.radius);
            expect(r, `radius ${t.radius}`).toBeGreaterThanOrEqual(t.w / 2 - 0.01);
          }
          const d = m.tiles[0].w;
          let checked = 0;
          for (let seed = 1; seed <= 3000 && checked < 20; seed++) {
            const q = generateQuestion(seed, level, 0);
            if (q.kind !== 'numberOrder') continue;
            checked++;
            for (let i = 0; i < q.tiles.length; i++) {
              for (let j = i + 1; j < q.tiles.length; j++) {
                const dist = Math.hypot(q.tiles[i].x - q.tiles[j].x, q.tiles[i].y - q.tiles[j].y) * m.inner;
                expect(dist, `seed ${seed} tiles ${i},${j}`).toBeGreaterThanOrEqual(d - 0.01);
              }
            }
          }
          expect(checked).toBe(20);
        });
      }
    }
  }
});
