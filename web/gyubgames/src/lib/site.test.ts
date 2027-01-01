import { describe, expect, it } from 'vitest';
import { SITE_CONTACT_EMAIL, SITE_ORIGIN, canonicalRedirect, localeAlternates } from './site';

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

describe('canonicalRedirect', () => {
  const url = '/ko/games/brain-puzzle?level=2&x=1';
  it('production의 vercel.app은 정규 도메인으로 보낸다(경로와 쿼리 유지)', () => {
    expect(canonicalRedirect('gyubgames.vercel.app', 'production', url)).toBe(
      'https://gyubgames.com/ko/games/brain-puzzle?level=2&x=1',
    );
  });
  it('끝의 점이 있는 FQDN 호스트도 보낸다', () => {
    expect(canonicalRedirect('gyubgames.vercel.app.', 'production', '/ko?x=1')).toBe('https://gyubgames.com/ko?x=1');
    expect(canonicalRedirect('gyubgames.vercel.app.:443', 'production', '/')).toBe('https://gyubgames.com/');
  });
  it('포트가 붙어도 vercel.app이면 보낸다', () => {
    expect(canonicalRedirect('foo.vercel.app:443', 'production', '/')).toBe('https://gyubgames.com/');
  });
  it('preview는 건드리지 않는다', () => {
    expect(canonicalRedirect('gyubgames-git-x.vercel.app', 'preview', url)).toBeNull();
  });
  it('정규 도메인, localhost, VERCEL_ENV 없음은 null', () => {
    expect(canonicalRedirect('gyubgames.com', 'production', url)).toBeNull();
    expect(canonicalRedirect('localhost:3100', 'production', url)).toBeNull();
    expect(canonicalRedirect('foo.vercel.app', undefined, url)).toBeNull();
    expect(canonicalRedirect(null, 'production', url)).toBeNull();
  });
  it('비슷한 이름의 다른 도메인은 보내지 않는다', () => {
    expect(canonicalRedirect('evilvercel.app', 'production', url)).toBeNull();
    expect(canonicalRedirect('foo.vercel.app.evil.example', 'production', url)).toBeNull();
  });
  it('목적지는 경로에 //가 있어도 항상 정규 도메인이다', () => {
    const r = canonicalRedirect('a.vercel.app', 'production', '//evil.example/x');
    expect(r!.startsWith('https://gyubgames.com/')).toBe(true);
    expect(new URL(r!).origin).toBe('https://gyubgames.com');
  });
});

describe('연락처', () => {
  it('서비스용 주소다', () => {
    expect(SITE_CONTACT_EMAIL).toBe('contact@gyubgames.com');
  });
});
