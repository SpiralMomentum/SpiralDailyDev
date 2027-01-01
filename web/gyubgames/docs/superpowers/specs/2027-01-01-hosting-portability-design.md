# 호스팅 이식성 설계 (짧은 설계)

## 의도
지금은 Vercel(무료 Hobby, 비상업)에 배포하지만, 수익화나 순위표 서버(계획 2) 시점에 Cloudflare나 일반 Node 서버로 언제든 옮길 수 있어야 한다(사용자 요구, 2027-01-01). 옮길 때 고칠 곳을 설정과 어댑터로 한정한다.

## 목표 / 비목표
- 목표: 호스팅 회사에 따라 달라지는 값은 한 파일과 환경 변수로만 받는다. Vercel 전용 기능을 쓰지 못하게 CI로 막는다. 표준 Node 실행(standalone, Docker)으로도 동작함을 CI가 매번 증명한다.
- 비목표: 지금 Cloudflare에 실제 배포하거나 OpenNext/vinext를 도입하는 것(Next.js 16 기능 지원이 불확실, 옮길 때 시험 배포로 확인).
- 반목표: 호스팅 추상화 때문에 지금 기능이나 보안 설정(헤더, 쿠키 없음, 정규 도메인 리다이렉트)이 약해지는 것.

## 접근 (사용자 선택: B)
- A. 호스팅 전용 값을 한 파일과 환경 변수로 모으고, Vercel 전용 기능을 CI로 금지.
- **B. A + Docker(standalone) 빌드와 그 컨테이너 대상 prod e2e를 CI에서 매번 실행. 선택됨.** 아무 Node 서버로 옮길 수 있음이 계속 증명된다. CI 시간이 몇 분 는다.
- C. 완전 정적 export. 계획 2 서버를 같은 프로젝트에서 못 만들어 제외.

## 설계
1. `src/lib/deploy.ts`: 호스팅 의존 값의 유일한 출처.
   - `SITE_ORIGIN = "https://gyubgames.com"`(브랜드 값이라 코드 상수).
   - 런타임 환경 변수 `SITE_ENV`(`production` | `preview` | `development`, 없으면 리다이렉트 안 함), `REDIRECT_HOST_SUFFIXES`(쉼표 구분, 예: `.vercel.app`; Cloudflare로 옮기면 `.workers.dev` 등).
   - `canonicalRedirect(host, env, url)`는 `SITE_ENV === "production"`이고 호스트가 접미사 중 하나로 끝날 때만 `SITE_ORIGIN` + 경로 + 쿼리로 308. 목적지는 요청에서 만들지 않는다. 기존 정규화(대소문자, 포트, 끝 점) 유지.
   - `VERCEL_*` 변수는 코드 어디서도 읽지 않는다. Vercel 대시보드에 `SITE_ENV`(Production=production, Preview=preview)와 `REDIRECT_HOST_SUFFIXES=.vercel.app`을 설정한다.
2. 금지 규칙과 CI 검사(`npm run check:portability`):
   - 의존성과 import에 `@vercel/*` 금지, `vercel.json` 금지, 소스에서 `process.env.VERCEL` 금지.
   - 앱 소스(`src/**`, 테스트 제외)에서 Node 전용 모듈(`fs`, `path`, `child_process`, `node:*` 등) import 금지(ESLint `no-restricted-imports`). 서버 코드는 웹 표준 API(`fetch`, `Request`/`Response`, Web Crypto)만 쓴다. Cloudflare Workers 같은 비Node 런타임 대비.
3. standalone / Docker:
   - `NEXT_OUTPUT=standalone`일 때만 `output: "standalone"`(Vercel 빌드에는 영향 없음).
   - `Dockerfile`(멀티 스테이지, Node 24(Node 20은 2026-04-30 EOL), 비root 사용자, `.next/standalone` + `.next/static` + `public` 복사), `.dockerignore`.
   - CI 잡: 이미지 빌드 → `SITE_ENV=production REDIRECT_HOST_SUFFIXES=.vercel.app`로 실행 → 기존 prod e2e(보안 헤더, CSP 위반 0, 쿠키 없음, 308)를 컨테이너 대상으로 실행.
   - `playwright.prod.config.ts`는 `E2E_BASE_URL`이 있으면 서버를 띄우지 않고 그 주소를 쓴다. 기본은 지금처럼 `next start`(새 환경 변수로).
4. 계획 2 규칙(문서): 데이터 저장과 요청 횟수 제한은 인터페이스(포트) 뒤에 두고 구현(어댑터)만 호스팅별로 바꾼다.
5. 문서: `docs/operations/hosting-portability.md`(규칙, 환경 변수 표, Vercel 설정, Cloudflare·Docker로 옮기는 체크리스트). `security-runbook.md`의 Vercel 설정 항목에 환경 변수 추가.

## 빌더에게 맡기는 것
파일 내부 구조, 테스트 세부, Dockerfile 세부(보안 기본값 유지: 비root, 최소 이미지, lockfile 기반 설치).
