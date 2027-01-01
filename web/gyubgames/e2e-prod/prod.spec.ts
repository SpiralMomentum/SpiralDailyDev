import { expect, test, type Page } from '@playwright/test';
import { generateQuestion } from '../src/game/run';
import { solveOneStroke } from '../src/game/puzzles/oneStroke.solver';
import type { MemoryGridQ, NumberOrderQ, PuzzleKind, ShapeMatchQ, TraceShapeQ } from '../src/game/puzzles/types';

const EXPECTED = {
  'content-security-policy': [
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    'upgrade-insecure-requests',
  ].join('; '),
  'x-frame-options': 'DENY',
  'x-content-type-options': 'nosniff',
  'referrer-policy': 'strict-origin-when-cross-origin',
  'permissions-policy': 'camera=(), microphone=(), geolocation=(), payment=(), usb=(), browsing-topics=()',
  'strict-transport-security': 'max-age=63072000; includeSubDomains',
} as const;

function expectSecurityHeaders(headers: Record<string, string>) {
  for (const [k, v] of Object.entries(EXPECTED)) expect(headers[k], k).toBe(v);
  expect(headers['x-powered-by']).toBeUndefined();
}

test('/ko와 정적 JS 자산에 보안 헤더 전체가 있고 x-powered-by는 없다', async ({ request }) => {
  const res = await request.get('/ko');
  expect(res.status()).toBe(200);
  expectSecurityHeaders(res.headers());
  const html = await res.text();
  const src = /<script[^>]+src="(\/_next\/static\/[^"]+\.js)"/.exec(html)?.[1];
  expect(src).toBeTruthy();
  const asset = await request.get(src!);
  expect(asset.status()).toBe(200);
  expectSecurityHeaders(asset.headers());
});

test('Host를 위조해도 Link 헤더에 반영되지 않는다', async ({ request }) => {
  const res = await request.get('/ko', { headers: { Host: 'evil.example', 'X-Forwarded-Host': 'evil.example' } });
  expect(res.status()).toBe(200);
  const link = res.headers()['link'] ?? '';
  expect(link).not.toContain('evil.example');
  expect(link).not.toMatch(/rel="alternate"/);
});

test('리다이렉트 Location에도 위조 Host가 없다', async ({ request }) => {
  const res = await request.get('/', { headers: { Host: 'evil.example' }, maxRedirects: 0 });
  expect(res.status()).toBe(307);
  expect(res.headers()['location'] ?? '').not.toContain('evil.example');
});

test('어떤 응답에도 set-cookie가 없다(쿠키를 쓰지 않는다)', async ({ request }) => {
  for (const path of ['/', '/ko', '/en/privacy', '/ko/없는-페이지']) {
    const res = await request.get(path, { maxRedirects: 0 });
    expect(res.headers()['set-cookie'], `${path} (${res.status()})`).toBeUndefined();
    if (res.status() >= 300 && res.status() < 400) {
      const next = await request.get(res.headers()['location'], { maxRedirects: 0 });
      expect(next.headers()['set-cookie'], `${path} -> ${res.headers()['location']}`).toBeUndefined();
    }
  }
  expect((await request.get('/ko/없는-페이지')).status()).toBe(404);
});

test('production의 *.vercel.app 호스트는 정규 도메인으로 308, localhost는 그대로', async ({ request }) => {
  for (const host of ['gyubgames.vercel.app', 'gyubgames.vercel.app.']) {
    const res = await request.get('/ko/privacy?x=1', { headers: { Host: host }, maxRedirects: 0 });
    expect(res.status(), host).toBe(308);
    expect(res.headers()['location'], host).toBe('https://gyubgames.com/ko/privacy?x=1');
  }
  const local = await request.get('/ko/privacy?x=1', { headers: { Host: 'localhost:3100' }, maxRedirects: 0 });
  expect(local.status()).toBe(200);
  expect(local.headers()['location']).toBeUndefined();
});

test('hreflang과 canonical은 정규 도메인으로 고정된다', async ({ request }) => {
  const html = await (await request.get('/en/privacy', { headers: { Host: 'evil.example' } })).text();
  expect(html).toContain('<link rel="canonical" href="https://gyubgames.com/en/privacy"');
  expect(html).toContain('hrefLang="x-default" href="https://gyubgames.com/ko/privacy"');
  expect(html).not.toContain('evil.example');
});

test('/ko/privacy는 200이고 연락처가 보인다. 홈과 소개에 푸터 링크가 있다', async ({ page }) => {
  const res = await page.goto('/ko/privacy');
  expect(res!.status()).toBe(200);
  await expect(page.getByRole('link', { name: 'contact@gyubgames.com' })).toBeVisible();
  for (const path of ['/ko', '/ko/games/brain-puzzle']) {
    await page.goto(path);
    await expect(page.getByRole('link', { name: '개인정보 안내' })).toHaveAttribute('href', '/ko/privacy');
  }
});

// ---------- CSP 위반 수집 ----------

/** 마지막 동작 뒤 위반 이벤트가 도착할 시간을 준다. */
const settle = (page: Page) => page.evaluate(() => new Promise((r) => setTimeout(r, 100)));

async function watchCsp(page: Page) {
  const violations: string[] = [];
  await page.exposeFunction('__reportCsp', (d: string) => violations.push(d));
  await page.addInitScript(() => {
    document.addEventListener('securitypolicyviolation', (e) => {
      (window as unknown as { __reportCsp: (d: string) => void }).__reportCsp(`${e.violatedDirective} ${e.blockedURI}`);
    });
  });
  page.on('console', (m) => {
    if (/Content Security Policy|Refused to/i.test(m.text())) violations.push(`console: ${m.text()}`);
  });
  page.on('pageerror', (e) => {
    if (/Content Security Policy/i.test(e.message)) violations.push(`pageerror: ${e.message}`);
  });
  return violations;
}

test('수집기 자체 점검: 막혀야 하는 요청은 위반으로 잡힌다', async ({ page }) => {
  const violations = await watchCsp(page);
  await page.goto('/ko');
  await page.evaluate(() => {
    const img = document.createElement('img');
    img.src = 'http://evil.example/x.png';
    document.body.appendChild(img);
  });
  await expect.poll(() => violations.length).toBeGreaterThan(0);
});

/** 판의 seed는 crypto.getRandomValues(Uint32Array(1))에서 나온다. 같은 자리에 원하는 값을 넣어 퍼즐 종류를 고른다. */
async function forceSeed(page: Page, seed: number) {
  await page.addInitScript((s) => {
    const orig = crypto.getRandomValues.bind(crypto);
    crypto.getRandomValues = ((a: ArrayBufferView) => {
      if (a instanceof Uint32Array && a.length === 1) {
        a[0] = s;
        return a;
      }
      return orig(a as never);
    }) as typeof crypto.getRandomValues;
  }, seed);
}

function seedFor(kind: PuzzleKind): number {
  for (let seed = 1; seed < 5000; seed++) if (generateQuestion(seed, 1, 0).kind === kind) return seed;
  throw new Error(`no seed for ${kind}`);
}

async function solve(page: Page, seed: number) {
  const q = generateQuestion(seed, 1, 0);
  if (q.kind === 'numberOrder') {
    for (let v = 1; v <= (q as NumberOrderQ).tiles.length; v++) await page.locator(`button[data-value="${v}"]`).click();
  } else if (q.kind === 'memoryGrid') {
    const m = q as MemoryGridQ;
    await expect(page.locator('[data-cell][data-lit="true"]')).toHaveCount(m.targets.length);
    await expect(page.locator('[data-cell][data-lit="true"]')).toHaveCount(0, { timeout: m.showMs + 5000 });
    for (const c of m.targets) await page.locator(`[data-cell="${c}"]`).click();
  } else if (q.kind === 'shapeMatch') {
    const s = q as ShapeMatchQ;
    const used = new Set<string>();
    for (const item of s.items) {
      const slot = s.slots.find((x) => x.shape === item.shape && !used.has(x.id))!;
      used.add(slot.id);
      const from = (await page.locator(`[data-item-id="${item.id}"]`).boundingBox())!;
      const to = (await page.locator(`[data-slot-id="${slot.id}"]`).boundingBox())!;
      await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
      await page.mouse.down();
      await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 8 });
      await page.mouse.up();
    }
  } else {
    const t = q as TraceShapeQ;
    const box = (await page.locator('[data-trace-area]').boundingBox())!;
    const pts = [...t.path, t.path[0]];
    const at = ([x, y]: [number, number]) => [box.x + x * box.width, box.y + y * box.height] as const;
    await page.mouse.move(...at(pts[0]));
    await page.mouse.down();
    for (const p of pts.slice(1)) await page.mouse.move(...at(p), { steps: 15 });
    await page.mouse.up();
  }
}

const kinds: PuzzleKind[] = ['numberOrder', 'memoryGrid', 'shapeMatch', 'traceShape'];
for (const kind of kinds) {
  test(`CSP 위반 0건: 소개에서 난이도 1을 골라 ${kind} 한 문제를 푼다`, async ({ page }) => {
    const violations = await watchCsp(page);
    const seed = seedFor(kind);
    await forceSeed(page, seed);
    await page.goto('/ko');
    await settle(page);
    await page.getByRole('link', { name: '두뇌 퍼즐' }).click();
    await expect(page).toHaveURL(/\/ko\/games\/brain-puzzle$/);
    await settle(page);
    await page.getByRole('link', { name: /새싹/ }).click();
    await expect(page).toHaveURL(/\/ko\/games\/brain-puzzle\/play\?level=1$/);
    await expect(page.getByTestId('hud-correct')).toHaveText('0');
    await solve(page, seed);
    await expect(page.getByTestId('hud-correct')).toHaveText('1');
    await settle(page);
    expect(violations, violations.join('\n')).toEqual([]);
  });
}

for (const [game, title] of [['ice-cream-stack', '아이스크림 쌓기'], ['one-stroke', '한붓그리기']] as const) {
  test(`CSP 위반 0건: ${game} 한 문제를 푼다`, async ({ page }) => {
    const violations = await watchCsp(page);
    await forceSeed(page, 7);
    await page.goto('/ko');
    await page.getByRole('link', { name: title }).click();
    await expect(page).toHaveTitle(title);
    await page.getByRole('link', { name: /새싹/ }).click();
    await expect(page.getByTestId('hud-correct')).toHaveText('0');
    const q = generateQuestion(7, 1, 0, game);
    if (q.kind === 'iceCream') for (const f of q.layers) await page.locator(`[data-flavor="${f}"]`).click();
    if (q.kind === 'oneStroke') for (const n of solveOneStroke(q)) await page.locator(`[data-node="${n}"]`).click();
    await expect(page.getByTestId('hud-correct')).toHaveText('1');
    await settle(page);
    expect(violations, violations.join('\n')).toEqual([]);
  });
}

test('CSP 위반 0건: 테마 토글, 새로고침(첫 프레임부터 large), 개인정보 페이지', async ({ page }) => {
  const violations = await watchCsp(page);
  await page.goto('/ko');
  await page.getByRole('button', { name: '가 큰 글씨로 보기' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'large');
  await settle(page);

  await page.addInitScript(() => {
    requestAnimationFrame(() => {
      (window as unknown as { __firstFrameTheme: string }).__firstFrameTheme = document.documentElement.dataset.theme ?? '';
    });
  });
  await page.reload({ waitUntil: 'commit' });
  await page.waitForFunction(() => '__firstFrameTheme' in window);
  expect(await page.evaluate(() => (window as unknown as { __firstFrameTheme: string }).__firstFrameTheme)).toBe('large');
  await settle(page);

  await page.goto('/ko/privacy');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('개인정보 안내');
  await page.getByRole('button', { name: '기본 화면으로 보기' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'pastel');
  await settle(page);
  expect(violations, violations.join('\n')).toEqual([]);
});
