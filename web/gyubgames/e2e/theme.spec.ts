import { expect, test } from '@playwright/test';
import { generateQuestion } from '../src/game/run';

const MEMORY_SEED = (() => {
  for (let seed = 1; seed < 5000; seed++) if (generateQuestion(seed, 1, 0).kind === 'memoryGrid') return seed;
  throw new Error('no memoryGrid seed');
})();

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

for (const theme of ['pastel', 'large'] as const) {
  test(`${theme}: 유틸리티가 컴포넌트 규칙을 이기고 체크 표시는 타일 안에 놓인다`, async ({ page }) => {
    await page.goto('/ko/games/brain-puzzle/play?level=1');
    if (theme === 'large') await page.getByRole('button', { name: '가 큰 글씨로 보기' }).click();
    const r = await page.evaluate(() => {
      const probe = (cls: string) => {
        const el = document.createElement('div');
        el.className = cls;
        el.style.cssText = 'width:60px;height:60px;margin:40px';
        document.body.appendChild(el);
        return el;
      };
      const feedback = getComputedStyle(probe('card border-4 border-current'));
      const drag = getComputedStyle(probe('tile shadow-xl ring-4 ring-accent'));
      const done = probe('tile tile-done');
      const after = getComputedStyle(done, '::after');
      const t = done.getBoundingClientRect();
      const doneStyle = getComputedStyle(done);
      return {
        feedbackBorder: feedback.borderTopWidth,
        dragShadow: drag.boxShadow,
        donePosition: doneStyle.position,
        afterPosition: after.position,
        afterTop: after.top,
        afterRight: after.right,
        tileW: t.width,
      };
    });
    expect(r.feedbackBorder).toBe('4px');
    expect(r.dragShadow).toMatch(/rgb/);
    expect(r.dragShadow.match(/rgb/g)!.length).toBeGreaterThan(1); // ring + shadow
    expect(r.donePosition).not.toBe('static');
    if (theme === 'large') {
      expect(r.afterPosition).toBe('absolute');
      expect(parseFloat(r.afterTop)).toBeGreaterThanOrEqual(-12);
      expect(parseFloat(r.afterRight)).toBeGreaterThanOrEqual(-12);
    }
  });
}

// 화면 맞춤 수정으로 큰 글씨 테마의 글씨가 조용히 줄지 않게 지키는 검사.
for (const width of [320, 390]) {
  for (const [theme, hudMin, howToMin] of [['pastel', 18, 18], ['large', 22, 24]] as const) {
    test(`${theme} ${width}px: HUD 글씨 ${hudMin}px 이상, 안내 ${howToMin}px 이상`, async ({ page }) => {
      await page.setViewportSize({ width, height: 568 });
      await page.addInitScript((t) => localStorage.setItem('mgp.theme', t), theme);
      await page.goto('/ko/games/brain-puzzle/play?level=1');
      await expect(page.getByTestId('hud-time')).toBeVisible();
      const sizes = await page.locator('ul > li span').evaluateAll((els) =>
        els.map((el) => parseFloat(getComputedStyle(el).fontSize)),
      );
      expect(sizes.length).toBeGreaterThanOrEqual(5);
      for (const s of sizes) expect(s).toBeGreaterThanOrEqual(hudMin);
      const howTo = await page.getByTestId('how-to').evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
      expect(howTo).toBeGreaterThanOrEqual(howToMin);
    });
  }
}

test('large 저장값이면 첫 프레임부터 토글에 "기본 화면으로 보기"만 보인다', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('mgp.theme', 'large');
    const w = window as unknown as { __firstToggleText?: string };
    const probe = () => {
      const btn = document.querySelector<HTMLElement>('.theme-toggle');
      if (btn) w.__firstToggleText = btn.innerText.trim();
      else requestAnimationFrame(probe);
    };
    requestAnimationFrame(probe);
  });
  await page.goto('/ko', { waitUntil: 'commit' });
  await page.waitForFunction(() => '__firstToggleText' in window);
  expect(await page.evaluate(() => (window as unknown as { __firstToggleText: string }).__firstToggleText)).toBe('기본 화면으로 보기');
});

test('pastel 기억 격자: 켜진 칸은 색 말고 굵은 어두운 테두리로도 구분된다', async ({ page }) => {
  await page.clock.install();
  await page.goto('/ko/games/brain-puzzle/play?level=1&seed=' + MEMORY_SEED);
  await expect(page.locator('[data-cell][data-lit="true"]').first()).toBeVisible();
  const style = (lit: string) =>
    page.locator(`[data-cell][data-lit="${lit}"]`).first().evaluate((el) => {
      const s = getComputedStyle(el);
      return { w: s.borderTopWidth, c: s.borderTopColor };
    });
  const lit = await style('true');
  const unlit = await style('false');
  expect(lit.w).toBe('4px');
  expect(unlit.w).toBe('0px');
  expect(lit.c).toBe('rgb(59, 29, 74)');
});
