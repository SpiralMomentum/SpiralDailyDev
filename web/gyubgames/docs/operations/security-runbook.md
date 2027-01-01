# gyubgames 운영 보안 수칙

gyubgames.com을 운영하면서 지키는 보안 수칙과 사고 대응 순서. 공개 저장소에 있으므로 약점 목록이나 비밀 값은 적지 않는다(비공개 문서는 저장소 밖에 둔다).

## 1. 계정 (가장 중요)

사이트를 바꾸거나 도메인을 빼앗는 가장 쉬운 길은 계정 탈취다.

| 계정 | 필수 설정 |
|---|---|
| GitHub | 2단계 인증(앱 또는 보안 키), 복구 코드 오프라인 보관, 안 쓰는 Personal Access Token 삭제 |
| Vercel | 2단계 인증, GitHub 연동은 필요한 저장소에만 권한 부여 |
| Cloudflare | 2단계 인증, 도메인 Transfer Lock 켜짐 확인, 자동 갱신 켜짐 확인 |
| 이메일(위 계정들의 복구 메일) | 2단계 인증. 이 메일이 털리면 위 계정이 모두 넘어간다 |

- 비밀번호는 계정마다 다르게, 비밀번호 관리자에 보관한다.
- 분기마다 한 번: 각 계정의 로그인 기록, 연결된 앱, 토큰 목록을 확인한다.

## 2. 배포 설정 (Vercel / Cloudflare)

- Vercel 프로젝트 Root Directory: `web/gyubgames`.
- Vercel Deployment Protection: 미리보기(Preview) 배포는 로그인한 사람만 보게 한다.
- 환경 변수(비밀 아님): Production `SITE_ENV=production`, `REDIRECT_HOST_SUFFIXES=.vercel.app`, Preview `SITE_ENV=preview`. 자세한 표와 적용 순서(변수 설정 -> 배포 -> 308 확인, 변수는 새 배포부터 적용)는 `hosting-portability.md`. 비밀 값이 생기면 Vercel 환경 변수에만 두고 저장소에는 절대 커밋하지 않는다.
- Cloudflare DNS: Vercel로 가는 레코드는 프록시를 끈 DNS only(회색 구름)로 둔다. 켜면 Cloudflare 쿠키가 붙어 개인정보 안내("쿠키를 쓰지 않아요")와 어긋나고, Vercel과 이중 프록시가 된다.
- 배포 후 확인: `curl -sI https://gyubgames.com/ko`로 보안 헤더(CSP, HSTS, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy)와 `set-cookie` 없음을 확인한다.

## 3. 코드와 패키지

- `web/gyubgames`가 바뀌는 PR마다 CI(`.github/workflows/gyubgames.yaml`)가 취약점 검사(`npm audit`), 린트, 타입 검사, 단위 테스트, 배포용 빌드 e2e(보안 헤더, CSP 위반 0건, 리다이렉트)를 돌린다. 실패하면 병합하지 않는다.
- Dependabot이 매주 npm 보안·버전 업데이트 PR을 연다. 보안 업데이트는 CI 통과 후 바로 병합한다.
- 주간 OSV 스캔(`.github/workflows/security-scan.yaml`)이 저장소 전체 lockfile을 검사한다.
- 패키지를 새로 추가할 때는 주간 다운로드 수, 관리 상태, 설치 스크립트 유무를 확인한다. 꼭 필요한 것만 넣는다.
- `develop` 브랜치는 강제 푸시와 삭제가 막혀 있다.

## 4. 사고 대응

### 사이트가 이상하다(바뀐 화면, 모르는 스크립트, 다른 사이트로 이동)
1. Vercel → Deployments에서 마지막으로 정상이던 배포를 찾아 Promote(즉시 되돌리기).
2. GitHub `develop`의 최근 커밋과 Vercel 배포 기록에서 모르는 변경이 있는지 본다.
3. 모르는 변경이 있으면 계정 탈취로 보고 아래 "계정이 의심된다"를 진행한다.

### 계정이 의심된다
1. 해당 계정 비밀번호 변경, 모든 세션 로그아웃, 2단계 인증 재설정.
2. GitHub: Personal Access Token, SSH 키, Deploy key, 연결된 OAuth 앱을 점검하고 모르는 것은 삭제.
3. Vercel: 팀 멤버, 연동, 도메인 설정 점검. Cloudflare: DNS 레코드와 도메인 잠금 점검.
4. 복구 이메일 계정도 같은 순서로 점검.

### 취약점 제보를 받았다
1. 재현되는지 확인한다(공개 이슈로 논의하지 않는다).
2. 고친 뒤 배포하고, 제보자에게 결과를 알린다.

### 과도한 접속(DDoS, 봇)
- 지금은 정적 페이지라 Vercel 기본 방어로 흡수된다. 비용 알림이 오면 Vercel Firewall에서 해당 IP·국가를 차단한다.
- 서버 API(순위표)가 생기면 요청 크기·횟수 제한을 API 설계에 포함한다.

## 5. 연락처

- 사이트 문의: contact@gyubgames.com (Cloudflare Email Routing으로 운영자 메일함에 전달)
