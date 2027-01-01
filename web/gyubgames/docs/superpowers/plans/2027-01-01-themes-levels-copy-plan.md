# 테마, 난이도 이름, 친절한 문구 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 난이도를 이름 붙은 새 5단계로 바꾸고, 문구를 친절하게 고치고, 기본(pastel)/큰 글씨(large) 테마 전환을 넣는다.

**Architecture:** 난이도 값은 `src/game`의 레벨 표만 바꾼다(레벨 1 값은 그대로라 고정값 테스트 유지). 화면 이름은 메시지 파일에서. 테마는 `<html data-theme>` + CSS 변수 → Tailwind v4 `@theme` 토큰으로 노출하고, 컴포넌트의 고정 색 클래스를 토큰으로 바꾼다.

**Tech Stack:** 기존과 같음 (Next.js 16.5, next-intl 4, Tailwind v4, Vitest, Playwright).

**Spec:** `docs/superpowers/specs/2027-01-01-themes-levels-copy-design.md` (상위: `2027-01-01-brain-puzzle-design.md`)

## Global Constraints
- 기존 기준 유지: 본문 18px 이상, 터치 48px 이상, 명도 대비 4.5:1 이상(두 테마 모두), 폭 320px 화면, 퍼즐 본체에 글자 없음, 건강 효과 문구 금지, 모든 문구는 `messages/{ko,en,zh}.json`.
- 주소와 저장값의 난이도는 숫자 1~5. 화면에는 이름만.
- 제한 시간 모든 단계 60초(변경 없음).
- `src/game/**` 순수성 유지. `generateQuestion(42,1,0)` 등 기존 고정값 테스트는 바뀌면 안 된다(레벨 1 값 불변).

## Review Focus
1. 큰 글씨 테마 + 달인(숫자 16개, 6x6 칸, 짝 6쌍)에서 320px 화면에 타일이 겹치거나 화면 밖으로 나가는 경우: 모두 화면 안, 48px 이상, 숫자 타일 서로 겹치지 않음. (Task 4)
2. 큰 글씨 테마로 바꾼 뒤 새로고침: 기본 테마가 잠깐 보이지 않고 처음부터 큰 글씨. (Task 3)
3. 저장소를 못 쓰는 환경에서 테마 버튼: 오류 없이 현재 화면에서만 바뀜. (Task 3)
4. 이전 버전 저장값(`mgp.v1`)이 남아 있는 브라우저: 오류 없이 새 기록으로 시작. (Task 1)
5. 직전 판보다 점수가 낮을 때: 비교 문구를 보여 주지 않고 최고 기록만. (Task 2)

---

### Task 1: 새 난이도 값과 저장 데이터 v2

**Files:**
- Modify: `src/game/puzzles/numberOrder.ts` (COUNT), `memoryGrid.ts` (RULES), `shapeMatch.ts` (PAIRS), `traceShape.ts` (RULES), `src/game/difficulty.ts` (maxMistakes)
- Modify: 각 `*.test.ts`의 레벨 값 기대치
- Modify: `src/lib/localStore.ts`, `src/lib/localStore.test.ts`

**Interfaces:**
- Produces: `STORE_KEY = 'mgp.v2'`; `LocalData { version: 2; anonId: string; bestByLevel: Partial<Record<DifficultyLevel, number>>; lastByLevel: Partial<Record<DifficultyLevel, number>>; nickname: string | null }`; `recordLast(data: LocalData, level: DifficultyLevel, score: number): LocalData` (순수, 항상 덮어씀). `loadLocal`은 `mgp.v1`을 읽지 않는다(그대로 남겨 두고 무시).

**값 (스펙 표 그대로):**
- numberOrder COUNT `{1:4, 2:6, 3:9, 4:12, 5:16}`
- memoryGrid RULES `{1:{size:3,count:2,showMs:2500}, 2:{4,4,2000}, 3:{5,6,1500}, 4:{5,8,1200}, 5:{6,10,1000}}`
- shapeMatch PAIRS `{1:2, 2:3, 3:4, 4:5, 5:6}`
- traceShape RULES `{1:{3,0.12}, 2:{4,0.08}, 3:{6,0.06}, 4:{7,0.05}, 5:{8,0.045}}`
- difficulty maxMistakes `{1:5, 2:4, 3:3, 4:2, 5:1}`, timeLimitMs 모두 60_000, minAnswerMs 300

- [ ] **Step 1: 실패하는 테스트로 기대치 변경** — 각 퍼즐 테스트의 레벨별 개수/크기, `difficulty.test.ts` 규칙 표, numberOrder 200 seed × 5 레벨 배치 테스트(16개도 최소 거리 0.18, 0.1~0.9 안). localStore: `recordLast` 테스트, v2 저장/로드 왕복, `mgp.v1`에 값이 있어도 `loadLocal`이 빈 기록(`bestByLevel: {}`, `lastByLevel: {}`) 반환, 잘못된 `lastByLevel` 항목 버림.
- [ ] **Step 2: 실패 확인** — `npx vitest run src/game src/lib` / FAIL
- [ ] **Step 3: 값 변경과 localStore v2 구현.** numberOrder 16개가 배치 실패하지 않게 필요하면 대체 격자(gridLayout)를 4x4가 들어가도록 일반화한다(최소 거리 0.18 보장).
- [ ] **Step 4: 통과 확인** — `npx vitest run` 전체 PASS, 고정값 테스트(`rng.test.ts`, `run.test.ts`의 golden) 변경 없음 확인.
- [ ] **Step 5: Commit** — `feat(game): 난이도 5단계 재조정과 저장 데이터 v2`

---

### Task 2: 난이도 이름과 친절한 문구

**Files:**
- Modify: `messages/{ko,en,zh}.json`
- Modify: `src/app/[locale]/games/brain-puzzle/page.tsx`, `src/components/play/{Hud,PlayScreen,ResultView}.tsx`, 관련 테스트(`PlayScreen.test.tsx`, `e2e/*.spec.ts`의 문구 기대치)

**Interfaces:**
- Consumes: `recordLast`, `LocalData.lastByLevel` (Task 1)
- Produces: 메시지 키 `Game.levelName.{1..5}`, `Game.livesLeft`("기회 {count}번 남음"), `Game.correct`/`Game.wrong` 값 교체, `Game.introTitle`, `Game.intro`, `Result.title.time`/`Result.title.mistakes`, `Result.score`("{count}문제"), `Result.moreThanLast`("지난번보다 {diff}문제 더 맞혔어요"), `Result.sameAsLast`, `Result.bestIs`("최고 기록은 {best}문제예요"), `Result.newBest`("최고 기록이에요!"), `Result.retry`("한 번 더 하기"), `Result.changeLevel`("다른 난이도 고르기"). 문구는 스펙 3절 표 그대로, en/zh는 같은 말투.
- `ResultView` props에 `previousLast?: number`, `previousBest?: number` 추가(마운트 시점 값).

**규칙:**
- 소개 페이지: 제목 "오늘의 두뇌 운동", 단계 버튼에 이름과 "기회 N번". 숫자 단계 표기는 화면에서 제거.
- HUD: 하트 아이콘 대신 "기회 {count}번 남음" 글자.
- 결과: 제목은 끝난 이유별. 점수는 "{count}문제". 직전 점수가 있고 이번이 더 많으면 `moreThanLast`, 같으면 `sameAsLast`, 적으면 비교 문구 없음. 이번이 신기록이면 `newBest`, 아니면 `bestIs`. 결과 확정 시 `recordBest`와 `recordLast`를 함께 저장.

- [ ] **Step 1: 실패하는 테스트** — PlayScreen/ResultView 테스트: 직전 10 → 이번 12면 "지난번보다 2문제 더 맞혔어요", 직전 12 → 12면 "지난번과 같아요", 직전 14 → 12면 비교 문구 없음; 최고 14 → 12면 "최고 기록은 14문제예요", 최고 10 → 12면 "최고 기록이에요!"; 저장소에 `lastByLevel[level] = 12`. 소개 페이지 E2E: ko에서 "새싹"~"달인" 5개 링크, href `play?level=1..5`. 3개 메시지 파일 키 일치 테스트(키 집합 비교).
- [ ] **Step 2: 실패 확인** — `npm test` / FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — `npm test && npm run e2e && npm run lint`
- [ ] **Step 5: Commit** — `feat: 난이도 이름과 친절한 문구`

---

### Task 3: 테마 시스템 (pastel / large)

**Files:**
- Modify: `src/app/globals.css` (테마 변수와 `@theme` 토큰)
- Modify: `src/app/[locale]/layout.tsx` (`data-theme` 초기화 인라인 스크립트, 상단 바)
- Create: `src/components/theme/ThemeToggle.tsx`, `src/lib/theme.ts`, 테스트 `src/lib/theme.test.ts`, `src/components/theme/ThemeToggle.test.tsx`
- Modify: `src/components/puzzles/*.tsx`, `src/components/play/*.tsx`, 소개/포털 페이지 — 고정 색 클래스(emerald, slate, amber, blue, white 등)를 토큰 클래스로 교체
- Modify: `messages/*.json` (`Theme.toLarge`: "가 큰 글씨로 보기", `Theme.toDefault`: "기본 화면으로 보기")

**Interfaces:**
- Produces: `type ThemeId = 'pastel' | 'large'`, `THEME_KEY = 'mgp.theme'`, `readTheme(storage: Storage | null): ThemeId` (없거나 이상하면 'pastel'), `writeTheme(storage: Storage | null, theme: ThemeId): void` (예외 삼킴), `applyTheme(theme: ThemeId): void` (`document.documentElement.dataset.theme`). 인라인 스크립트는 같은 키·같은 기본값을 쓰는 짧은 문자열로 `<head>`에 넣는다(`suppressHydrationWarning`을 `<html>`에).
- 토큰(예시, 빌더가 확정): `--color-bg, --color-surface, --color-ink, --color-ink-soft, --color-accent, --color-accent-ink, --color-tile, --color-tile-ink, --color-tile-shadow, --color-done, --color-done-ink, --color-line`, `--border-w`, `--font-scale`, `--tile-max`. 값은 스펙 1절의 색.

**규칙:**
- large: 글씨 약 1.3배(본문 22px 이상, 안내 24px 이상), 3~4px 검은 테두리, 누른 타일 체크 표시, `transition`/`animation` 없음(`prefers-reduced-motion`과 별개로 항상).
- pastel: 젤리 그림자(아래쪽 단색 box-shadow), 둥근 모서리.
- 버튼은 오른쪽 위, 글자 표시, 48px 이상. 누르면 즉시 전환하고 저장.

- [ ] **Step 1: 실패하는 테스트** — `theme.test.ts`: readTheme 기본값/잘못된 값/저장소 예외, writeTheme 예외 삼킴. `ThemeToggle.test.tsx`: 누르면 `data-theme`가 large로, 문구가 "기본 화면으로 보기"로, 저장소에 'large'. E2E `e2e/theme.spec.ts`: 토글 → 새로고침 → 첫 페인트부터 `html[data-theme=large]`(`page.goto` 직후 `waitUntil:'commit'` 시점에 속성 확인), 두 테마에서 HUD 안내 글씨 computed font-size(pastel ≥ 18px, large ≥ 24px).
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** (토큰 도입 → 컴포넌트 교체 → 토글/스크립트)
- [ ] **Step 4: 통과 확인** — `npm test && npm run e2e && npm run lint && npm run build`
- [ ] **Step 5: Commit** — `feat: 기본/큰 글씨 테마 전환`

---

### Task 4: 두 테마 × 새 난이도 화면 검증

**Files:**
- Modify: `e2e/play.spec.ts` (320px 테스트를 두 테마로 반복, 레벨 5 추가)
- Modify(필요 시): 퍼즐 컴포넌트 CSS

**규칙:** 테마(pastel, large) × 퍼즐 4종 × 레벨 3과 5에서, 320x568과 320x460(짝 맞추기) 화면의 모든 `[data-hit]`이 화면 안(가로·세로), 48px 이상. 숫자 타일은 원 중심 거리 ≥ 지름(겹침 없음). 큰 글씨 테마에서 타일이 많으면 보드 폭에 맞춰 줄이되 48px 아래로는 줄이지 않는다(컨테이너 쿼리 단위 `cqw` 등). 짝 맞추기 6쌍이 320x460에 안 들어가면 스펙대로 5쌍으로 줄이고(Task 1 값 수정 + 테스트) 그 사실을 보고한다.

- [ ] **Step 1: 실패하는 E2E 확장**
- [ ] **Step 2: 실패 확인** — `npm run e2e`
- [ ] **Step 3: CSS 수정**
- [ ] **Step 4: 통과 확인** — `npm test && npm run e2e`(2회) `&& npm run lint && npm run build`
- [ ] **Step 5: Commit** — `test: 두 테마와 새 난이도의 작은 화면 검증`
