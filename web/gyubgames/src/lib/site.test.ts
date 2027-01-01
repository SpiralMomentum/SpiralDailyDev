import { describe, expect, it } from 'vitest';
import { SITE_CONTACT_EMAIL, localeAlternates } from './site';
import { SITE_ORIGIN } from './deploy';

describe('localeAlternates', () => {
  it('홈은 세 언어와 x-default(ko)를 정규 도메인으로 만든다', () => {
    expect(localeAlternates('ko', '')).toEqual({
      canonical: 'https://gyubgames.com/ko',
      languages: {
        ko: 'https://gyubgames.com/ko',
        en: 'https://gyubgames.com/en',
        zh: 'https://gyubgames.com/zh',
        'x-default': 'https://gyubgames.com/ko',
      },
    });
  });
  it('하위 경로와 현재 언어의 canonical', () => {
    const a = localeAlternates('en', '/privacy');
    expect(a.canonical).toBe('https://gyubgames.com/en/privacy');
    expect(a.languages.zh).toBe('https://gyubgames.com/zh/privacy');
    expect(a.languages['x-default']).toBe('https://gyubgames.com/ko/privacy');
  });
  it('모든 URL이 SITE_ORIGIN으로 시작한다', () => {
    const a = localeAlternates('zh', '/games/brain-puzzle');
    for (const v of [a.canonical, ...Object.values(a.languages)]) expect(v.startsWith(SITE_ORIGIN + '/')).toBe(true);
  });
});

describe('연락처', () => {
  it('서비스용 주소다', () => {
    expect(SITE_CONTACT_EMAIL).toBe('contact@gyubgames.com');
  });
});
