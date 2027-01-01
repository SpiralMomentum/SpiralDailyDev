import { describe, expect, it } from 'vitest';
import { SITE_ORIGIN, canonicalRedirect, parseDeployEnv } from './deploy';

describe('parseDeployEnv', () => {
  it('SITE_ENV는 세 값만 받고 나머지는 undefined', () => {
    expect(parseDeployEnv({ SITE_ENV: 'production' }).siteEnv).toBe('production');
    expect(parseDeployEnv({ SITE_ENV: 'preview' }).siteEnv).toBe('preview');
    expect(parseDeployEnv({ SITE_ENV: 'development' }).siteEnv).toBe('development');
    expect(parseDeployEnv({ SITE_ENV: 'Production' }).siteEnv).toBeUndefined();
    expect(parseDeployEnv({}).siteEnv).toBeUndefined();
  });
  it('접미사는 쉼표로 나누고 공백, 빈 값을 버리고 소문자로 만든다', () => {
    expect(parseDeployEnv({ REDIRECT_HOST_SUFFIXES: ' .Vercel.app, ,.workers.dev ' }).suffixes).toEqual([
      '.vercel.app',
      '.workers.dev',
    ]);
    expect(parseDeployEnv({}).suffixes).toEqual([]);
  });
});

describe('canonicalRedirect', () => {
  const url = '/ko/games/brain-puzzle?level=2&x=1';
  const prod = { siteEnv: 'production', suffixes: ['.vercel.app'] } as const;
  it('production의 접미사 호스트는 정규 도메인으로 보낸다(경로와 쿼리 유지)', () => {
    expect(canonicalRedirect('gyubgames.vercel.app', prod, url)).toBe(
      'https://gyubgames.com/ko/games/brain-puzzle?level=2&x=1',
    );
  });
  it('끝의 점, 포트, 대문자를 정규화한다', () => {
    expect(canonicalRedirect('gyubgames.vercel.app.', prod, '/ko?x=1')).toBe('https://gyubgames.com/ko?x=1');
    expect(canonicalRedirect('gyubgames.vercel.app.:443', prod, '/')).toBe('https://gyubgames.com/');
    expect(canonicalRedirect('foo.vercel.app:443', prod, '/')).toBe('https://gyubgames.com/');
    expect(canonicalRedirect('Foo.VERCEL.app', prod, '/')).toBe('https://gyubgames.com/');
  });
  it('접미사는 설정으로 바뀐다(Cloudflare)', () => {
    const cf = { siteEnv: 'production', suffixes: ['.workers.dev'] } as const;
    expect(canonicalRedirect('x.workers.dev', cf, '/')).toBe('https://gyubgames.com/');
    expect(canonicalRedirect('x.vercel.app', cf, '/')).toBeNull();
  });
  it('production이 아니거나 접미사 설정이 없으면 null', () => {
    expect(canonicalRedirect('a-git-x.vercel.app', { siteEnv: 'preview', suffixes: ['.vercel.app'] }, url)).toBeNull();
    expect(canonicalRedirect('a.vercel.app', { siteEnv: undefined, suffixes: ['.vercel.app'] }, url)).toBeNull();
    expect(canonicalRedirect('a.vercel.app', { siteEnv: 'production', suffixes: [] }, url)).toBeNull();
  });
  it('정규 도메인, localhost, 호스트 없음은 null', () => {
    expect(canonicalRedirect('gyubgames.com', prod, url)).toBeNull();
    expect(canonicalRedirect('localhost:3100', prod, url)).toBeNull();
    expect(canonicalRedirect(null, prod, url)).toBeNull();
  });
  it('비슷한 이름의 다른 도메인은 보내지 않는다', () => {
    expect(canonicalRedirect('evilvercel.app', prod, url)).toBeNull();
    expect(canonicalRedirect('foo.vercel.app.evil.example', prod, url)).toBeNull();
  });
  it('목적지는 경로에 //가 있어도 항상 정규 도메인이다', () => {
    const r = canonicalRedirect('a.vercel.app', prod, '//evil.example/x');
    expect(new URL(r!).origin).toBe(SITE_ORIGIN);
  });
});
