import { describe, expect, it } from 'vitest';
import { parseTestSeed } from './testSeed';

describe('parseTestSeed', () => {
  it('개발 환경에서 유효한 uint32를 받는다', () => {
    expect(parseTestSeed('42', 'development')).toBe(42);
    expect(parseTestSeed('0', 'test')).toBe(0);
    expect(parseTestSeed('4294967295', 'development')).toBe(4294967295);
  });

  it.each(['', 'abc', '-1', '1.5', '4294967296', '1e3', ' 7', '0x10', undefined, ['1', '2']])(
    '개발 환경에서도 잘못된 값 %j은 무시한다',
    (raw) => {
      expect(parseTestSeed(raw, 'development')).toBeNull();
    },
  );

  it('production에서는 유효한 값도 무시한다', () => {
    expect(parseTestSeed('42', 'production')).toBeNull();
  });
});
