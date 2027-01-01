import { defineConfig } from '@playwright/test';

// production 빌드 대상 검증. 3000번 포트는 개발 서버용이라 쓰지 않는다.
// E2E_BASE_URL이 있으면 서버를 띄우지 않고 그 주소(예: Docker 컨테이너)를 검사한다.
const external = process.env.E2E_BASE_URL;

export default defineConfig({
  testDir: './e2e-prod',
  workers: 1,
  use: { baseURL: external ?? 'http://localhost:3100' },
  webServer: external
    ? undefined
    : {
        // SITE_ENV=production, REDIRECT_HOST_SUFFIXES: 배포 환경처럼 띄워 *.vercel.app 308 리다이렉트를 검증한다.
        command:
          'npm run build && SITE_ENV=production REDIRECT_HOST_SUFFIXES=.vercel.app npx next start -p 3100',
        url: 'http://localhost:3100/ko',
        reuseExistingServer: false,
        timeout: 300_000,
      },
});
