const UINT32_MAX = 4_294_967_295;

/**
 * E2E 재현용 `?seed=` 값. production에서는 항상 무시한다(점수 조작 방지).
 * 0..2^32-1의 10진 정수 문자열만 받는다.
 */
export function parseTestSeed(raw: string | string[] | undefined, nodeEnv: string | undefined): number | null {
  if (nodeEnv === 'production') return null;
  if (typeof raw !== 'string' || !/^\d{1,10}$/.test(raw)) return null;
  const n = Number(raw);
  return n <= UINT32_MAX ? n : null;
}
