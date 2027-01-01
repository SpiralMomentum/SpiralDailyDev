# 호스팅 이식성

설계: `docs/superpowers/specs/2027-01-01-hosting-portability-design.md`. 목표는 Vercel에서 Cloudflare나 일반 Node 서버로 옮길 때 고칠 곳을 설정과 어댑터로 한정하는 것이다.

## 규칙
0. 런타임은 Node 24(Docker, CI). 로컬은 Node 20.9 이상이면 동작하도록 `engines`는 지정하지 않는다.
1. 호스팅에 따라 달라지는 값은 `src/lib/deploy.ts`와 환경 변수로만 받는다. `VERCEL_*` 변수는 코드에서 읽지 않는다.
2. `@vercel/*` 패키지(의존성, import), `vercel.json`/`vercel.ts`, 코드의 `VERCEL*` 환경 변수 토큰은 금지한다. 검사 범위는 `src/`, `e2e/`, `e2e-prod/`, `scripts/`, 루트 설정 파일이다(주석 제외). `npm run check:portability`가 CI에서 막는다.
3. `src/**`(테스트 제외)는 Node 전용 모듈(`fs`, `path`, `node:*` 등)을 import하지 않는다(ESLint `no-restricted-imports`). 서버 코드는 `fetch`, `Request`/`Response`, Web Crypto 같은 웹 표준 API만 쓴다.
4. 계획 2(순위표 서버) 규칙: 데이터 저장과 요청 횟수 제한은 인터페이스(포트) 뒤에 두고, 구현(어댑터)만 호스팅별로 바꾼다.
5. 보안 헤더, 쿠키 없음, 정규 도메인 리다이렉트는 호스팅이 바뀌어도 약해지지 않아야 한다. prod e2e가 Vercel 방식(`next start`)과 standalone 컨테이너 양쪽에서 검증한다.

## 환경 변수

| 이름 | 시점 | 값 | 설명 |
|---|---|---|---|
| `SITE_ENV` | 런타임 | `production` / `preview` / `development` | `production`일 때만 정규 도메인 리다이렉트가 동작한다. 없거나 다른 값이면 리다이렉트 안 함. |
| `REDIRECT_HOST_SUFFIXES` | 런타임 | 쉼표 구분, 예: `.vercel.app` | 이 접미사로 끝나는 호스트 접속을 `https://gyubgames.com`으로 308. **접미사는 반드시 `.`로 시작하고 라벨이 둘 이상**이어야 한다(`vercel.app`, `.com`, `.app`은 무시됨: 다른 도메인까지 걸리거나 정규 도메인이 자기 자신으로 리다이렉트되는 것을 막는다). 정규 도메인과 그 하위 도메인은 항상 제외. Cloudflare로 옮기면 `.workers.dev` 등을 추가한다. |
| `NEXT_OUTPUT` | 빌드 | `standalone` | 설정하면 `output: "standalone"`으로 빌드한다. Vercel에는 설정하지 않는다. |
| `PORT`, `HOSTNAME` | 런타임(standalone) | 기본 3000, `0.0.0.0` | Dockerfile이 설정한다. |
| `NEXT_TELEMETRY_DISABLED` | 빌드, 런타임 | `1` | Dockerfile이 설정한다. |

`SITE_ORIGIN`(`https://gyubgames.com`)은 브랜드 값이라 코드 상수다.

## Vercel 설정 (바뀌는 것은 환경 변수뿐)
- Production: `SITE_ENV=production`, `REDIRECT_HOST_SUFFIXES=.vercel.app`
- Preview: `SITE_ENV=preview` (`REDIRECT_HOST_SUFFIXES`는 없어도 된다)
- 빌드 건너뛰기(Ignored Build Step / 루트 폴더 변경 없으면 건너뛰기)를 켜 두면, 환경 변수만 바꾼 뒤의 Redeploy는 "Canceled"로 끝난다(마지막 커밋에 `web/gyubgames` 변경이 없으므로). 그때는 설정을 잠시 Automatic으로 돌려 Redeploy하고 다시 켜거나, `web/gyubgames`를 바꾸는 커밋으로 배포한다.
- 적용 순서(중요): 1) Vercel에 Production/Preview 환경 변수를 먼저 설정, 2) 코드를 merge/배포(Vercel 환경 변수 변경은 새 배포부터 적용되므로 변수 설정 후의 배포여야 한다. 이미 떠 있는 배포에는 적용되지 않는다), 3) 확인: `curl -sI -H 'Host: <project>.vercel.app' https://<deployment-url>/ko`가 308이고 Location이 `https://gyubgames.com/ko`인지 본다.
- 이 변수들이 없으면 `*.vercel.app` 리다이렉트가 꺼진다. 배포 후 실제 `*.vercel.app` 주소가 308로 정규 도메인에 가는지 확인한다.

## Docker (standalone)
```bash
docker build -t gyubgames web/gyubgames
docker run --rm -p 3100:3000 -e SITE_ENV=production -e REDIRECT_HOST_SUFFIXES=.vercel.app gyubgames
E2E_BASE_URL=http://localhost:3100 npm run e2e:prod   # web/gyubgames에서
```
Docker 없이 같은 결과를 확인하려면: `NEXT_OUTPUT=standalone npm run build`, `public`과 `.next/static`을 `.next/standalone`에 복사(Dockerfile과 동일), `PORT=3100 HOSTNAME=0.0.0.0 SITE_ENV=production REDIRECT_HOST_SUFFIXES=.vercel.app node .next/standalone/server.js`. 이어서 `E2E_BASE_URL=http://localhost:3100 npm run e2e:prod`.

## 다른 호스트로 옮기는 체크리스트
1. 새 호스트의 기본 도메인 접미사를 `REDIRECT_HOST_SUFFIXES`에 넣고 `SITE_ENV=production` 설정.
2. Node 서버: Docker 이미지를 그대로 실행. 80/443 종단(TLS)과 HSTS는 앞단 프록시에서 확인.
3. Cloudflare: OpenNext 등 어댑터는 시험 배포로 Next.js 16 기능(cacheComponents, proxy) 지원을 먼저 확인한다(미검증).
4. 옮긴 뒤 `E2E_BASE_URL=<새 주소> npm run e2e:prod`로 헤더, CSP, 쿠키, 308을 확인한다.
5. 정적 자산 캐시와 `_next/static` 헤더가 보안 헤더를 유지하는지 확인한다(prod e2e 1번).
