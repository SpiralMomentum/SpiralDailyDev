# 두뇌 퍼즐 구현 계획 1/3: 로컬에서 플레이 가능한 게임

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 로컬 브라우저에서 3개 언어로 두뇌 퍼즐 한 판(퍼즐 4종 랜덤 출제, 난이도 5단계, 시간/오답 종료, 결과와 내 최고 기록)을 끝까지 플레이할 수 있게 만든다.

**Architecture:** Next.js(App Router, TypeScript) 프로젝트. 게임 로직은 React와 무관한 순수 함수 모듈(`src/game`)로 두고, 같은 seed·난이도·입력 기록이면 항상 같은 점수가 나오게 만든다(계획 2에서 서버가 같은 모듈로 점수를 재계산한다). 화면은 DOM/SVG + Pointer Events. 이 계획에서는 seed를 브라우저에서 만든다. 계획 2에서 서버 발급으로 바꾼다.

**Tech Stack:** Node 20, Next.js(create-next-app 최신), TypeScript strict, next-intl, Vitest + Testing Library, Playwright.

**Spec:** `docs/superpowers/specs/2027-01-01-brain-puzzle-design.md`

**전체 계획 구성**
- 계획 1 (이 문서): 플레이 가능한 게임
- 계획 2: 판 발급/제출 API, PostgreSQL, 점수 재계산, 순위표, 닉네임 필터, 요청 수 제한
- 계획 3: 검색 노출(퍼즐 설명 페이지, sitemap, hreflang, OG), 픽셀 아트, Vercel 배포, 도메인, Search Console

## Global Constraints

- 프로젝트 루트: `/Users/gyubinhwang/WebProjects/mini-game-portal`
- 지원 언어: `ko`, `en`, `zh`(간체). 모든 페이지 주소는 `/{locale}/...`. `/`는 브라우저 언어로 리다이렉트, 기본값 `ko`.
- 화면 문구는 `messages/{ko,en,zh}.json`에만 둔다. 컴포넌트에 문구를 하드코딩하지 않는다.
- 퍼즐 화면은 글자에 의존하지 않는다(숫자, 그림, 도형만).
- 본문 글씨 18px 이상, 터치 영역 48px 이상, 명도 대비 4.5:1 이상.
- 건강 효과(치매 예방·개선 등) 문구 금지. "두뇌 운동" 수준만.
- `src/game/**`는 React, DOM, `Date.now()`, `Math.random()`을 쓰지 않는다. 시간은 인자로 받는다.
- 입력은 Pointer Events로 처리한다(마우스와 터치 공통).

## Review Focus

1. 터치 기기에서 한 번 눌렀는데 이벤트가 두 번 들어오는 경우: 같은 문제에 답이 두 번 기록되면 안 된다. (Task 6 테스트)
2. 탭을 백그라운드로 보냈다가 돌아온 경우: 흐른 시간은 실제 시간대로 계산되고, 제한 시간이 지났으면 돌아오자마자 판이 끝난다. (Task 4 테스트)
3. 제한 시간 직후에 들어온 답: 브라우저 쪽 진행과 `scoreRun` 재계산 모두에서 무시되어 두 결과가 같다. (Task 4 테스트)
4. localStorage를 쓸 수 없거나(사파리 개인정보 보호 모드) 저장된 값이 깨진 경우: 오류 없이 기본값으로 동작한다. (Task 5 테스트)
5. 폭 320px 작은 화면: 모든 퍼즐 조작 요소가 화면 안에 들어오고 48px 이상이다. (Task 8 E2E)

---

### Task 1: 프로젝트 생성, 다국어 라우팅, 테스트 도구

**Files:**
- Create: create-next-app 기본 파일 일체
- Create: `src/i18n/routing.ts`, `src/i18n/request.ts`, next-intl 미들웨어 파일(설치된 next-intl 버전 문서의 파일명을 따른다)
- Create: `src/app/[locale]/layout.tsx`, `src/app/[locale]/page.tsx`
- Create: `messages/ko.json`, `messages/en.json`, `messages/zh.json`
- Create: `vitest.config.ts`, `playwright.config.ts`, `e2e/locale.spec.ts`
- Test: `e2e/locale.spec.ts`

**Interfaces:**
- Produces: `routing.locales = ['ko','en','zh'] as const`, `routing.defaultLocale = 'ko'`, `type Locale`. 메시지 키 네임스페이스 `Portal`, `Game`, `Result`.

- [ ] **Step 1: 프로젝트 생성**

Run: `cd /Users/gyubinhwang/WebProjects/mini-game-portal && npx create-next-app@latest . --ts --app --src-dir --eslint --tailwind --no-import-alias --use-npm`
기존 `docs/` 폴더는 유지한다. 이어서 `git init -b main`.
Expected: `npm run dev` 후 `http://localhost:3000` 응답 200.

- [ ] **Step 2: 의존성 설치**

Run: `npm i next-intl && npm i -D vitest @vitejs/plugin-react jsdom @testing-library/react @testing-library/user-event @playwright/test && npx playwright install chromium`
`package.json` scripts: `"test": "vitest run"`, `"e2e": "playwright test"`. Playwright `webServer`는 `npm run dev`, baseURL `http://localhost:3000`.

- [ ] **Step 3: 실패하는 E2E 작성**

```ts
// e2e/locale.spec.ts
test('루트는 기본 언어로 이동', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveURL(/\/ko$/);
});
for (const [locale, lang] of [['ko','ko'],['en','en'],['zh','zh']]) {
  test(`${locale} 첫 화면`, async ({ page }) => {
    await page.goto(`/${locale}`);
    await expect(page.locator('html')).toHaveAttribute('lang', lang);
    await expect(page.getByRole('link', { name: /.+/ }).first()).toHaveAttribute('href', `/${locale}/games/brain-puzzle`);
  });
}
```
(브라우저 언어 헤더를 강제하지 않는 Playwright 기본값이 `en-US`이면 첫 테스트는 `test.use({ locale: 'ko-KR' })`로 고정한다.)

- [ ] **Step 4: 실행해서 실패 확인**

Run: `npm run e2e -- e2e/locale.spec.ts`
Expected: FAIL (`/ko` 라우트 없음)

- [ ] **Step 5: next-intl 라우팅 구현**

설치된 next-intl 버전의 App Router 가이드대로 routing, request config, 미들웨어, `[locale]` 레이아웃을 만든다. 레이아웃은 `<html lang={locale}>`, 본문 기본 글씨 `font-size: 18px`. 포털 첫 화면은 게임 카드 1개(`/${locale}/games/brain-puzzle` 링크, 문구 키 `Portal.brainPuzzleTitle`). 기본 생성된 `src/app/page.tsx`는 삭제한다.

- [ ] **Step 6: 테스트 통과 확인**

Run: `npm run e2e -- e2e/locale.spec.ts && npm run lint`
Expected: PASS, lint 오류 0

- [ ] **Step 7: Commit**

```bash
git add -A && git commit -m "chore: Next.js 프로젝트와 ko/en/zh 라우팅 구성"
```

---

### Task 2: 결정적 난수와 난이도 규칙

**Files:**
- Create: `src/game/rng.ts`, `src/game/difficulty.ts`
- Test: `src/game/rng.test.ts`, `src/game/difficulty.test.ts`

**Interfaces:**
- Produces:
  - `interface Rng { next(): number; int(min: number, maxInclusive: number): number; pick<T>(items: readonly T[]): T; shuffle<T>(items: readonly T[]): T[] }`
  - `createRng(seed: number): Rng` (mulberry32, `seed >>> 0`)
  - `deriveSeed(seed: number, index: number): number` (문제별 독립 seed, 정수 해시)
  - `type DifficultyLevel = 1 | 2 | 3 | 4 | 5`
  - `interface DifficultyRule { timeLimitMs: number; maxMistakes: number; minAnswerMs: number }`
  - `DIFFICULTY_RULES: Record<DifficultyLevel, DifficultyRule>`
  - `isDifficultyLevel(value: unknown): value is DifficultyLevel`

- [ ] **Step 1: 실패하는 테스트 작성**

```ts
// rng.test.ts
it('같은 seed는 같은 수열', () => {
  const a = createRng(42), b = createRng(42);
  expect([a.next(), a.next(), a.next()]).toEqual([b.next(), b.next(), b.next()]);
});
it('다른 seed는 다른 수열', () => {
  expect(createRng(1).next()).not.toEqual(createRng(2).next());
});
it('int는 경계 포함 범위', () => {
  const r = createRng(7);
  const v = Array.from({ length: 1000 }, () => r.int(1, 3));
  expect(new Set(v)).toEqual(new Set([1, 2, 3]));
});
it('shuffle은 원본을 바꾸지 않고 같은 원소를 가진다', () => {
  const src = [1, 2, 3, 4, 5];
  const out = createRng(3).shuffle(src);
  expect(src).toEqual([1, 2, 3, 4, 5]);
  expect([...out].sort()).toEqual(src);
});
it('deriveSeed는 index마다 다르고 재현된다', () => {
  expect(deriveSeed(42, 0)).toBe(deriveSeed(42, 0));
  expect(deriveSeed(42, 0)).not.toBe(deriveSeed(42, 1));
});

// difficulty.test.ts
it('난이도 규칙 값', () => {
  expect(DIFFICULTY_RULES).toEqual({
    1: { timeLimitMs: 180_000, maxMistakes: 5, minAnswerMs: 300 },
    2: { timeLimitMs: 150_000, maxMistakes: 4, minAnswerMs: 300 },
    3: { timeLimitMs: 120_000, maxMistakes: 3, minAnswerMs: 300 },
    4: { timeLimitMs: 90_000,  maxMistakes: 3, minAnswerMs: 300 },
    5: { timeLimitMs: 60_000,  maxMistakes: 2, minAnswerMs: 300 },
  });
});
it('isDifficultyLevel', () => {
  expect([1, 5].every(isDifficultyLevel)).toBe(true);
  expect([0, 6, 2.5, '3', null].some(isDifficultyLevel)).toBe(false);
});
```

- [ ] **Step 2: 실패 확인** — Run: `npx vitest run src/game` / Expected: FAIL (모듈 없음)
- [ ] **Step 3: `rng.ts`, `difficulty.ts` 구현** (위 Interfaces 그대로. 수치는 테스트 값이 기준이며 스펙상 빌더 재량 항목이다)
- [ ] **Step 4: 통과 확인** — Run: `npx vitest run src/game` / Expected: PASS
- [ ] **Step 5: Commit** — `git commit -am "feat(game): 결정적 난수와 난이도 규칙"` (새 파일은 `git add src/game` 먼저)

---

### Task 3: 퍼즐 4종 (생성기와 정답 판정)

**Files:**
- Create: `src/game/puzzles/types.ts`, `numberOrder.ts`, `memoryGrid.ts`, `shapeMatch.ts`, `traceShape.ts`, `registry.ts`
- Test: 같은 폴더에 `*.test.ts` 4개 + `registry.test.ts`

**Interfaces:**
- Consumes: `Rng`, `DifficultyLevel` (Task 2)
- Produces:
  - `type PuzzleKind = 'numberOrder' | 'memoryGrid' | 'shapeMatch' | 'traceShape'`
  - `interface PuzzleDefinition<Q, A> { kind: PuzzleKind; generate(rng: Rng, level: DifficultyLevel): Q; check(question: Q, answer: A): boolean }`
  - 문제/답 타입 (모두 JSON 직렬화 가능해야 한다):
    - `NumberOrderQ = { kind:'numberOrder'; tiles: { value: number; x: number; y: number }[] }` (x, y는 0~1 정규화 좌표), `NumberOrderA = number[]` (누른 순서의 value)
    - `MemoryGridQ = { kind:'memoryGrid'; size: number; targets: number[]; showMs: number }` (칸 번호 0..size²-1), `MemoryGridA = number[]`
    - `ShapeMatchQ = { kind:'shapeMatch'; items: { id: string; shape: ShapeId }[]; slots: { id: string; shape: ShapeId }[] }`, `ShapeMatchA = { itemId: string; slotId: string }[]`
    - `TraceShapeQ = { kind:'traceShape'; path: [number, number][]; tolerance: number }` (정규화 좌표 꼭짓점), `TraceShapeA = [number, number][]` (사용자 궤적, 소수 셋째 자리 반올림)
    - `type ShapeId = 'circle' | 'square' | 'triangle' | 'star' | 'heart' | 'diamond'`
  - `type Question = NumberOrderQ | MemoryGridQ | ShapeMatchQ | TraceShapeQ`
  - `PUZZLES: Record<PuzzleKind, PuzzleDefinition<any, any>>`, `checkAnswer(q: Question, answer: unknown): boolean` (잘못된 형태의 answer는 false, 예외 없음)

**난이도별 값 (빌더가 조정 가능하나 아래로 시작):**

| 레벨 | numberOrder 개수 | memoryGrid size / 목표 수 / showMs | shapeMatch 쌍 | traceShape 꼭짓점 / tolerance |
|---|---|---|---|---|
| 1 | 4 | 3 / 2 / 2500 | 2 | 3 / 0.12 |
| 2 | 5 | 3 / 3 / 2200 | 3 | 4 / 0.10 |
| 3 | 6 | 4 / 4 / 2000 | 3 | 4 / 0.08 |
| 4 | 8 | 4 / 5 / 1700 | 4 | 5 / 0.07 |
| 5 | 9 | 5 / 6 / 1500 | 4 | 6 / 0.06 |

**판정 규칙:**
- numberOrder: 답이 `1..n` 오름차순과 정확히 같으면 정답. 타일 좌표는 서로 겹치지 않게(중심 간 거리 0.18 이상) 배치.
- memoryGrid: 답의 집합이 targets 집합과 같으면 정답(순서 무관, 중복 있으면 오답).
- shapeMatch: 모든 item이 정확히 한 번씩, 같은 shape의 slot에 매칭되면 정답.
- traceShape: 궤적 점 30개 이상, 경로 위 일정 간격 샘플점의 90% 이상이 궤적에서 tolerance 이내이고, 궤적 점의 평균 경로 거리가 tolerance 이하이면 정답.

- [ ] **Step 1: 실패하는 테스트 작성** (퍼즐마다 같은 패턴)

```ts
// numberOrder.test.ts
it('같은 seed·레벨이면 같은 문제', () => {
  expect(numberOrder.generate(createRng(1), 3)).toEqual(numberOrder.generate(createRng(1), 3));
});
it('레벨별 개수', () => {
  expect(numberOrder.generate(createRng(1), 1).tiles).toHaveLength(4);
  expect(numberOrder.generate(createRng(1), 5).tiles).toHaveLength(9);
});
it('타일이 겹치지 않고 0~1 안에 있다', () => { /* 모든 쌍 거리 >= 0.18, 좌표 0..1 */ });
it('정답/오답 판정', () => {
  const q = numberOrder.generate(createRng(1), 1);
  expect(numberOrder.check(q, [1, 2, 3, 4])).toBe(true);
  expect(numberOrder.check(q, [1, 3, 2, 4])).toBe(false);
  expect(numberOrder.check(q, [1, 2, 3])).toBe(false);
});

// memoryGrid.test.ts
it('정답은 순서 무관, 중복은 오답', () => {
  const q = memoryGrid.generate(createRng(5), 2); // targets 3개
  expect(memoryGrid.check(q, [...q.targets].reverse())).toBe(true);
  expect(memoryGrid.check(q, [q.targets[0], q.targets[0], q.targets[1]])).toBe(false);
});

// shapeMatch.test.ts
it('모든 쌍을 같은 모양에 매칭하면 정답, 하나라도 틀리거나 빠지면 오답', () => { ... });

// traceShape.test.ts
it('경로를 촘촘히 따라간 궤적은 정답', () => {
  const q = traceShape.generate(createRng(9), 3);
  expect(traceShape.check(q, densify(q.path, 60))).toBe(true); // densify: 테스트 헬퍼
});
it('경로 절반만 따라가면 오답', () => { ... });
it('경로에서 tolerance의 2배 떨어진 궤적은 오답', () => { ... });
it('점 29개 이하는 오답', () => { ... });

// registry.test.ts
it('잘못된 형태의 답은 예외 없이 false', () => {
  const q = PUZZLES.numberOrder.generate(createRng(1), 1);
  for (const bad of [null, 'x', {}, [null], [[1, 2]]]) expect(checkAnswer(q, bad)).toBe(false);
});
```

- [ ] **Step 2: 실패 확인** — Run: `npx vitest run src/game/puzzles` / Expected: FAIL
- [ ] **Step 3: 퍼즐 4종과 registry 구현.** `checkAnswer`는 kind별 형태 검사 후 `check` 호출. traceShape 도형은 꼭짓점 수에 맞는 정다각형을 rng로 회전·크기(0.5~0.8) 변형해 만든다.
- [ ] **Step 4: 통과 확인** — Run: `npx vitest run src/game` / Expected: PASS
- [ ] **Step 5: Commit** — `git add src/game && git commit -m "feat(game): 퍼즐 4종 생성기와 판정"`

---

### Task 4: 판 진행(reducer)과 점수 재계산(scoreRun)

**Files:**
- Create: `src/game/run.ts`
- Test: `src/game/run.test.ts`

**Interfaces:**
- Consumes: `createRng`, `deriveSeed`, `DIFFICULTY_RULES`, `PUZZLES`, `checkAnswer`, `Question`
- Produces:
  - `generateQuestion(seed: number, level: DifficultyLevel, index: number): Question` — `deriveSeed(seed, index)`로 만든 rng에서 종류를 `pick`한 뒤 해당 퍼즐 `generate`. 이전 답과 무관하다.
  - `interface AnswerEntry { index: number; answer: unknown; atMs: number }` (atMs: 판 시작부터 경과 ms)
  - `type EndReason = 'time' | 'mistakes'`
  - `interface RunState { seed: number; level: DifficultyLevel; index: number; question: Question; log: AnswerEntry[]; correct: number; mistakes: number; elapsedMs: number; ended: EndReason | null }`
  - `type RunAction = { type: 'answer'; answer: unknown; atMs: number } | { type: 'tick'; atMs: number }`
  - `initRun(seed: number, level: DifficultyLevel): RunState`
  - `runReducer(state: RunState, action: RunAction): RunState` — 순수 함수. 끝난 판에는 아무 변화 없음. `atMs >= timeLimitMs`인 answer는 기록하지 않고 `ended='time'`. `atMs`가 직전 기록보다 작으면 무시.
  - `interface ScoreResult { valid: boolean; reason?: 'order' | 'tooFast' | 'overTime' | 'malformed'; score: number; correct: number; mistakes: number }`
  - `scoreRun(seed: number, level: DifficultyLevel, log: AnswerEntry[]): ScoreResult` — 로그를 처음부터 재생. index가 0부터 1씩 증가하지 않으면 `order`, atMs가 감소하면 `order`, 직전 답과의 간격이 `minAnswerMs` 미만인 답이 3개 이상이면 `tooFast`, `atMs >= timeLimitMs`인 항목이 있으면 `overTime`, 배열/필드 형태가 틀리면 `malformed`. 오답이 maxMistakes에 도달한 뒤의 항목이 있으면 `order`.
  - 점수: `score = correct` (스펙: 맞힌 수 기본. 보너스는 넣지 않는다)

- [ ] **Step 1: 실패하는 테스트 작성**

```ts
const solve = (q: Question): unknown => /* 테스트 헬퍼: kind별 정답 생성 */;
const playCorrect = (seed: number, level: DifficultyLevel, n: number, gapMs = 1000) => {
  let s = initRun(seed, level);
  for (let i = 0; i < n; i++) s = runReducer(s, { type: 'answer', answer: solve(s.question), atMs: (i + 1) * gapMs });
  return s;
};

it('generateQuestion은 재현된다', () => {
  expect(generateQuestion(42, 3, 7)).toEqual(generateQuestion(42, 3, 7));
});
it('20문제 안에 4종이 모두 나온다 (seed 1~20 모두)', () => { ... });
it('정답 5개 후 상태', () => {
  const s = playCorrect(42, 1, 5);
  expect(s.correct).toBe(5); expect(s.index).toBe(5); expect(s.log).toHaveLength(5);
});
it('오답이 maxMistakes에 도달하면 mistakes로 끝난다', () => {
  let s = initRun(42, 5); // maxMistakes 2
  s = runReducer(s, { type: 'answer', answer: [], atMs: 1000 });
  s = runReducer(s, { type: 'answer', answer: [], atMs: 2000 });
  expect(s.ended).toBe('mistakes');
  expect(runReducer(s, { type: 'answer', answer: [], atMs: 3000 })).toBe(s);
});
it('tick이 제한 시간을 넘으면 time으로 끝난다 (백그라운드 복귀)', () => {
  const s = runReducer(initRun(42, 5), { type: 'tick', atMs: 600_000 });
  expect(s.ended).toBe('time');
});
it('제한 시간 이후 답은 기록되지 않는다', () => {
  const s0 = initRun(42, 5);
  const s = runReducer(s0, { type: 'answer', answer: solve(s0.question), atMs: 60_000 });
  expect(s.log).toHaveLength(0); expect(s.ended).toBe('time');
});
it('reducer 결과와 scoreRun 재계산이 같다', () => {
  const s = playCorrect(42, 2, 12);
  expect(scoreRun(42, 2, s.log)).toEqual({ valid: true, score: 12, correct: 12, mistakes: 0 });
});
it('조작된 로그 거부', () => {
  const { log } = playCorrect(42, 2, 6);
  expect(scoreRun(42, 2, log.map((e, i) => ({ ...e, index: i === 2 ? 5 : e.index }))).reason).toBe('order');
  expect(scoreRun(42, 2, log.map((e, i) => ({ ...e, atMs: (i + 1) * 100 }))).reason).toBe('tooFast');
  expect(scoreRun(42, 2, [...log, { index: 6, answer: [], atMs: 150_000 }]).reason).toBe('overTime');
  expect(scoreRun(42, 2, 'x' as never).reason).toBe('malformed');
});
it('다른 seed로 재계산하면 점수가 달라진다', () => {
  const { log } = playCorrect(42, 2, 6);
  expect(scoreRun(43, 2, log).score).toBeLessThan(6);
});
```

- [ ] **Step 2: 실패 확인** — Run: `npx vitest run src/game/run.test.ts` / Expected: FAIL
- [ ] **Step 3: `run.ts` 구현** (위 Interfaces 그대로. `scoreRun`은 내부적으로 `runReducer`를 재사용해 두 경로의 판정이 갈라지지 않게 한다)
- [ ] **Step 4: 통과 확인** — Run: `npx vitest run src/game` / Expected: PASS
- [ ] **Step 5: Commit** — `git add src/game && git commit -m "feat(game): 판 진행 reducer와 점수 재계산"`

---

### Task 5: 브라우저 저장소 (최고 기록, 익명 ID)

**Files:**
- Create: `src/lib/localStore.ts`
- Test: `src/lib/localStore.test.ts`

**Interfaces:**
- Produces:
  - `const STORE_KEY = 'mgp.v1'`
  - `interface LocalData { version: 1; anonId: string; bestByLevel: Partial<Record<DifficultyLevel, number>>; nickname: string | null }` (2단계 계정 이전을 위해 버전 필드 유지)
  - `loadLocal(storage: Storage | null): LocalData` — 없거나 깨졌거나 storage가 null/예외면 새 기본값(`anonId`는 `crypto.randomUUID()`).
  - `saveLocal(storage: Storage | null, data: LocalData): void` — 예외를 삼킨다.
  - `recordBest(data: LocalData, level: DifficultyLevel, score: number): LocalData` — 순수 함수, 더 높을 때만 갱신.
  - `getBrowserStorage(): Storage | null` — 접근 시 예외면 null.

- [ ] **Step 1: 실패하는 테스트 작성**

```ts
it('저장 후 불러오면 같다', () => { /* jsdom localStorage */ });
it('깨진 JSON이면 기본값', () => {
  localStorage.setItem(STORE_KEY, '{oops');
  expect(loadLocal(localStorage).bestByLevel).toEqual({});
});
it('storage가 null이면 기본값, save는 예외 없음', () => {
  expect(loadLocal(null).version).toBe(1);
  expect(() => saveLocal(null, loadLocal(null))).not.toThrow();
});
it('getItem이 예외를 던져도 기본값', () => {
  const broken = { getItem: () => { throw new Error('denied'); } } as unknown as Storage;
  expect(loadLocal(broken).version).toBe(1);
});
it('recordBest는 더 높을 때만 갱신하고 원본을 바꾸지 않는다', () => {
  const d = { ...loadLocal(null), bestByLevel: { 2: 10 } };
  expect(recordBest(d, 2, 8).bestByLevel[2]).toBe(10);
  expect(recordBest(d, 2, 12).bestByLevel[2]).toBe(12);
  expect(d.bestByLevel[2]).toBe(10);
});
```

- [ ] **Step 2: 실패 확인** — Run: `npx vitest run src/lib` / Expected: FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — Run: `npx vitest run src/lib` / Expected: PASS
- [ ] **Step 5: Commit** — `git add src/lib && git commit -m "feat: 브라우저 저장소(최고 기록, 익명 ID)"`

---

### Task 6: 퍼즐 화면 컴포넌트 4종

**Files:**
- Create: `src/components/puzzles/NumberOrderView.tsx`, `MemoryGridView.tsx`, `ShapeMatchView.tsx`, `TraceShapeView.tsx`, `ShapeIcon.tsx`, `PuzzleView.tsx`
- Test: `src/components/puzzles/*.test.tsx`

**Interfaces:**
- Consumes: 문제 타입들 (Task 3)
- Produces: `interface PuzzleViewProps<Q> { question: Q; onAnswer(answer: unknown): void }`, `PuzzleView(props: PuzzleViewProps<Question>)` — kind로 분기. 모든 View는 문제 하나당 `onAnswer`를 정확히 한 번 호출한다(이후 입력 무시). 부모는 `key={index}`로 문제마다 새로 마운트한다.

**동작 규칙:**
- NumberOrder: 틀린 숫자를 누르는 즉시 그때까지의 순서로 `onAnswer`(오답), 마지막 숫자까지 맞게 누르면 `onAnswer`(정답). 누른 타일은 표시가 바뀐다.
- MemoryGrid: `showMs` 동안 목표 칸 표시 후 숨김. 숨긴 뒤에만 입력 가능. 목표 수만큼 고르면 `onAnswer`.
- ShapeMatch: item을 끌어 slot에 놓는다. 다른 모양 slot에 놓으면 즉시 `onAnswer`(오답), 모두 맞게 놓으면 `onAnswer`. 드래그는 `setPointerCapture` 사용.
- TraceShape: SVG에 점선 경로. pointerdown~pointerup 궤적을 정규화 좌표로 모아 pointerup에 `onAnswer`.
- 모든 터치 요소 최소 48×48px, `touch-action: none`(드래그·그리기 영역).

- [ ] **Step 1: 실패하는 테스트 작성**

```tsx
it('NumberOrder: 순서대로 누르면 정답 배열로 한 번 호출', async () => { /* 1..4 클릭 → onAnswer([1,2,3,4]) 1회 */ });
it('NumberOrder: 틀리면 즉시 호출되고 이후 입력은 무시', async () => { /* 1,3 → onAnswer([1,3]); 이어서 2 클릭해도 호출 1회 */ });
it('같은 타일에 pointerup이 두 번 와도 한 번만 기록', () => { /* fireEvent 두 번 → 누른 순서에 중복 없음 */ });
it('MemoryGrid: 보여 주는 동안은 입력 무시, 숨긴 뒤 목표 수만큼 고르면 호출', () => { /* vi.useFakeTimers, showMs 경과 */ });
it('ShapeMatch: 모두 맞게 놓으면 정답 매칭 배열로 호출', () => { ... });
it('TraceShape: pointerup에 정규화 좌표 배열로 호출', () => { ... });
it('모든 버튼/타일의 최소 크기 클래스가 48px 이상', () => { /* 공통 클래스 존재 확인 */ });
```

- [ ] **Step 2: 실패 확인** — Run: `npx vitest run src/components` / Expected: FAIL
- [ ] **Step 3: 컴포넌트 구현** (도형은 `ShapeIcon`에서 SVG로 직접 그린다. 색은 명도 대비 4.5:1 이상)
- [ ] **Step 4: 통과 확인** — Run: `npx vitest run src/components` / Expected: PASS
- [ ] **Step 5: Commit** — `git add src/components && git commit -m "feat: 퍼즐 화면 4종"`

---

### Task 7: 게임 페이지 (시작, 플레이, 결과)

**Files:**
- Create: `src/app/[locale]/games/brain-puzzle/page.tsx` (소개 + 난이도 선택, 서버 컴포넌트)
- Create: `src/app/[locale]/games/brain-puzzle/play/page.tsx`, `src/components/play/PlayScreen.tsx` (클라이언트), `Hud.tsx`, `ResultView.tsx`
- Modify: `messages/{ko,en,zh}.json` (`Game.*`, `Result.*` 키)
- Test: `src/components/play/PlayScreen.test.tsx`

**Interfaces:**
- Consumes: `initRun`, `runReducer`, `RunState`, `DIFFICULTY_RULES`, `isDifficultyLevel`, `PuzzleView`, `loadLocal`/`saveLocal`/`recordBest`/`getBrowserStorage`
- Produces: 플레이 주소 `/{locale}/games/brain-puzzle/play?level=1..5`. 잘못된 level이면 소개 페이지로 리다이렉트. `PlayScreen({ level, seed, now }: { level: DifficultyLevel; seed: number; now?: () => number })` — `now` 기본값 `performance.now`, 테스트에서 주입.

**동작 규칙:**
- seed는 이 계획에서는 `crypto.getRandomValues`로 만든 32비트 정수(계획 2에서 서버 발급으로 교체).
- 경과 시간 = `now() - 시작 시각`. 250ms마다 `tick`, `visibilitychange`로 보이게 될 때도 즉시 `tick`.
- HUD: 남은 시간(초), 남은 기회(하트 아이콘, 숫자 병기), 맞힌 수.
- 정답/오답 시 0.4초 피드백 표시 후 다음 문제.
- 판이 끝나면 ResultView: 점수, 끝난 이유, 이 난이도 내 최고 기록(신기록 표시), "다시 하기", "난이도 바꾸기". 결과 직후 `recordBest` 저장.
- 소개 페이지 문구에 건강 효과 표현 금지.

- [ ] **Step 1: 실패하는 테스트 작성**

```tsx
it('정답을 내면 맞힌 수가 오른다', () => { /* seed 고정, generateQuestion으로 정답 계산해 PuzzleView 조작 또는 onAnswer 경로 사용 */ });
it('제한 시간이 지나면 결과 화면과 끝난 이유(time)', () => { /* now 주입으로 60_001ms 진행, level 5 */ });
it('결과에서 최고 기록이 저장된다', () => { /* localStorage의 bestByLevel 확인 */ });
it('visibilitychange 후 시간이 지났으면 바로 결과 화면', () => { ... });
```

- [ ] **Step 2: 실패 확인** — Run: `npx vitest run src/components/play` / Expected: FAIL
- [ ] **Step 3: 페이지와 컴포넌트 구현, 3개 언어 문구 작성**
- [ ] **Step 4: 통과 확인** — Run: `npm test` / Expected: 전체 PASS
- [ ] **Step 5: Commit** — `git add -A && git commit -m "feat: 두뇌 퍼즐 시작·플레이·결과 화면"`

---

### Task 8: 전체 흐름 E2E와 작은 화면 검증

**Files:**
- Create: `e2e/play.spec.ts`
- Create: `src/app/[locale]/games/brain-puzzle/play/testSeed.ts` — `NODE_ENV !== 'production'`일 때만 `?seed=` 쿼리를 허용하는 헬퍼(E2E 재현용)

**Interfaces:**
- Consumes: 플레이 주소, `generateQuestion` (테스트에서 정답 계산)

- [ ] **Step 1: 실패하는 E2E 작성**

```ts
test('ko: 난이도 1 선택 → 3문제 정답 → 시간 종료 → 결과', async ({ page }) => {
  await page.clock.install();
  await page.goto('/ko/games/brain-puzzle');
  // 난이도 1 선택, ?seed=42로 진입, generateQuestion(42,1,i)로 정답 조작 3회
  await page.clock.fastForward(180_001);
  await expect(page.getByTestId('result-score')).toHaveText('3');
});
test('en, zh 결과 화면 문구가 각 언어로 나온다', async ({ page }) => { ... });
test.describe('320px 화면', () => {
  test.use({ viewport: { width: 320, height: 568 } });
  test('퍼즐 4종의 조작 요소가 화면 안에 있고 48px 이상', async ({ page }) => {
    // seed를 바꿔 가며 4종을 모두 띄우고, [data-hit] 요소의 boundingBox 검사
  });
});
test('잘못된 level은 소개 페이지로', async ({ page }) => {
  await page.goto('/ko/games/brain-puzzle/play?level=9');
  await expect(page).toHaveURL(/\/ko\/games\/brain-puzzle$/);
});
```

- [ ] **Step 2: 실패 확인** — Run: `npm run e2e` / Expected: FAIL (testSeed 미구현 등)
- [ ] **Step 3: testSeed 헬퍼 구현, 퍼즐 조작 요소에 `data-hit` 속성 추가, 320px에서 넘치는 부분 수정**
- [ ] **Step 4: 통과 확인** — Run: `npm test && npm run e2e && npm run lint && npm run build` / Expected: 모두 성공
- [ ] **Step 5: Commit** — `git add -A && git commit -m "test: 플레이 전체 흐름과 320px 화면 E2E"`
