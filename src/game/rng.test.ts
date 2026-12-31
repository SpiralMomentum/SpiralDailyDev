import { describe, expect, it } from 'vitest';
import { createRng, deriveSeed } from './rng';

describe('rng', () => {
  it('같은 seed는 같은 수열', () => {
    const a = createRng(42), b = createRng(42);
    expect([a.next(), a.next(), a.next()]).toEqual([b.next(), b.next(), b.next()]);
  });
  it('다른 seed는 다른 수열', () => {
    expect(createRng(1).next()).not.toEqual(createRng(2).next());
  });
  it('int는 경계 포함 범위', () => {
    const r = createRng(7);
    const v = Array.from({ length: 1000 }, () => r.int(1, 3));
    expect(new Set(v)).toEqual(new Set([1, 2, 3]));
  });
  it('shuffle은 원본을 바꾸지 않고 같은 원소를 가진다', () => {
    const src = [1, 2, 3, 4, 5];
    const out = createRng(3).shuffle(src);
    expect(src).toEqual([1, 2, 3, 4, 5]);
    expect([...out].sort()).toEqual(src);
  });
  it('deriveSeed는 index마다 다르고 재현된다', () => {
    expect(deriveSeed(42, 0)).toBe(deriveSeed(42, 0));
    expect(deriveSeed(42, 0)).not.toBe(deriveSeed(42, 1));
  });
});

describe('rng golden values (서버 재생과 비트 단위로 같아야 한다)', () => {
  it('createRng(42)의 처음 3개 값', () => {
    const r = createRng(42);
    expect([r.next(), r.next(), r.next()]).toEqual([
      0.6011037519201636, 0.44829055899754167, 0.8524657934904099,
    ]);
  });
  it('deriveSeed(42, 0)', () => {
    expect(deriveSeed(42, 0)).toBe(862081050);
  });
});
