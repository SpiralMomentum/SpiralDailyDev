import { defineConfig } from '@playwright/test';

// production 빌드(next start) 대상 검증. 3000번 포트는 개발 서버용이라 쓰지 않는다.
export default defineConfig({
  testDir: './e2e-prod',
  workers: 1,
  use: { baseURL: 'http://localhost:3100' },
  webServer: {
    command: 'npm run build && npx next start -p 3100',
    url: 'http://localhost:3100/ko',
    reuseExistingServer: false,
    timeout: 300_000,
  },
});
