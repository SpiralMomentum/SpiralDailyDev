import { NextResponse, type NextRequest } from 'next/server';
import createMiddleware from 'next-intl/middleware';
import { routing } from './i18n/routing';
import { canonicalRedirect } from './lib/site';

const intlMiddleware = createMiddleware(routing);

export default function proxy(request: NextRequest) {
  const target = canonicalRedirect(
    request.headers.get('host'),
    process.env.VERCEL_ENV,
    request.nextUrl.pathname + request.nextUrl.search,
  );
  if (target) return NextResponse.redirect(target, 308);
  return intlMiddleware(request);
}

export const config = {
  matcher: '/((?!api|_next|_vercel|.*\\..*).*)',
};
