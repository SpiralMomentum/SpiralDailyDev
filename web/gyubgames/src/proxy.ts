import { NextResponse, type NextRequest } from 'next/server';
import createMiddleware from 'next-intl/middleware';
import { routing } from './i18n/routing';
import { canonicalRedirect, parseDeployEnv } from './lib/deploy';

const intlMiddleware = createMiddleware(routing);

export default function proxy(request: NextRequest) {
  const target = canonicalRedirect(
    request.headers.get('host'),
    // 변수 이름을 하나씩 직접 읽는다. process.env를 통째로 넘기면 빌드·배포 환경에 따라
    // 값이 채워지지 않을 수 있다(Next 문서: process.env는 구조분해·객체 접근이 보장되지 않음).
    parseDeployEnv({
      SITE_ENV: process.env.SITE_ENV,
      REDIRECT_HOST_SUFFIXES: process.env.REDIRECT_HOST_SUFFIXES,
    }),
    request.nextUrl.pathname + request.nextUrl.search,
  );
  if (target) return NextResponse.redirect(target, 308);
  return intlMiddleware(request);
}

export const config = {
  matcher: '/((?!api|_next|_vercel|.*\\..*).*)',
};
