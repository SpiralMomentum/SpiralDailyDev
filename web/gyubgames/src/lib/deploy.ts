/**
 * 호스팅에 따라 달라지는 값의 유일한 출처. 다른 파일은 호스팅 환경 변수(VERCEL_* 등)를 읽지 않는다.
 * 환경 변수 설명은 docs/operations/hosting-portability.md.
 */
export const SITE_ORIGIN = 'https://gyubgames.com';

export type SiteEnv = 'production' | 'preview' | 'development';

export interface DeployEnv {
  siteEnv: SiteEnv | undefined;
  /** 정규 도메인으로 보낼 호스트 접미사(소문자). 예: ['.vercel.app'] */
  suffixes: readonly string[];
}

// 점으로 시작하고 라벨이 둘 이상(.vercel.app). 'vercel.app'은 evilvercel.app까지, '.com'은 정규 도메인까지 걸리므로 무시한다.
const SUFFIX_RE = /^\.[a-z0-9-]+(\.[a-z0-9-]+)+$/;
const SITE_HOST = new URL(SITE_ORIGIN).hostname;

const SITE_ENVS: readonly string[] = ['production', 'preview', 'development'];

/** 환경 변수 객체(process.env 등)에서 배포 설정을 읽는다. 순수 함수. */
export function parseDeployEnv(env: Record<string, string | undefined>): DeployEnv {
  const raw = env.SITE_ENV?.trim();
  return {
    siteEnv: raw !== undefined && SITE_ENVS.includes(raw) ? (raw as SiteEnv) : undefined,
    suffixes: (env.REDIRECT_HOST_SUFFIXES ?? '')
      .split(',')
      .map((s) => s.trim().toLowerCase())
      .filter((s) => SUFFIX_RE.test(s)),
  };
}

/**
 * production에서 접미사 목록에 해당하는 호스트(예: *.vercel.app) 접속은 정규 도메인으로 보낸다.
 * Host는 판단에만 쓰고 목적지는 SITE_ORIGIN에 경로를 붙여 만든다. pathAndQuery는 '/경로?쿼리' 형태.
 */
export function canonicalRedirect(
  host: string | null | undefined,
  env: DeployEnv,
  pathAndQuery: string,
): string | null {
  if (env.siteEnv !== 'production' || !host) return null;
  const hostname = host.split(':')[0].toLowerCase().replace(/\.$/, '');
  if (hostname === SITE_HOST || hostname.endsWith(`.${SITE_HOST}`)) return null;
  if (!env.suffixes.some((s) => hostname.endsWith(s))) return null;
  return SITE_ORIGIN + (pathAndQuery.startsWith('/') ? pathAndQuery : `/${pathAndQuery}`);
}
