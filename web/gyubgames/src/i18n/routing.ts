import { defineRouting } from 'next-intl/routing';

export const routing = defineRouting({
  locales: ['ko', 'en', 'zh'] as const,
  defaultLocale: 'ko',
  // 브라우저 언어나 이전 방문 쿠키와 상관없이 `/`는 항상 한국어로 보낸다.
  localeDetection: false,
  // hreflang은 요청 Host를 그대로 쓰는 Link 헤더 대신 metadata(정규 도메인 고정)로 낸다.
  alternateLinks: false,
  // localeDetection이 꺼져 있어 쿠키를 읽지 않으므로 NEXT_LOCALE 쿠키를 심지 않는다(개인정보 안내: 쿠키 없음).
  localeCookie: false,
});

export type Locale = (typeof routing.locales)[number];
