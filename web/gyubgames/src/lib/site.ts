export const SITE_ORIGIN = 'https://gyubgames.com';
export const SITE_CONTACT_EMAIL = 'contact@gyubgames.com';

const LOCALES = ['ko', 'en', 'zh'] as const;
const DEFAULT_LOCALE = 'ko';

/** hreflang과 canonical. 항상 정규 도메인으로 만든다(요청 Host는 쓰지 않는다). */
export function localeAlternates(locale: string, pathWithoutLocale: string) {
  const url = (l: string) => `${SITE_ORIGIN}/${l}${pathWithoutLocale}`;
  return {
    canonical: url(locale),
    languages: {
      ...Object.fromEntries(LOCALES.map((l) => [l, url(l)])),
      'x-default': url(DEFAULT_LOCALE),
    } as Record<string, string>,
  };
}

/**
 * production의 *.vercel.app 접속은 정규 도메인으로 보낸다. Host는 판단에만 쓰고 목적지는 SITE_ORIGIN에 경로를 붙여 만든다.
 * pathAndQuery는 '/경로?쿼리' 형태.
 */
export function canonicalRedirect(
  host: string | null | undefined,
  vercelEnv: string | undefined,
  pathAndQuery: string,
): string | null {
  if (vercelEnv !== 'production' || !host) return null;
  const hostname = host.split(':')[0].toLowerCase().replace(/\.$/, '');
  if (!hostname.endsWith('.vercel.app')) return null;
  return SITE_ORIGIN + (pathAndQuery.startsWith('/') ? pathAndQuery : `/${pathAndQuery}`);
}
