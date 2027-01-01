import { SITE_ORIGIN } from './deploy';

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
