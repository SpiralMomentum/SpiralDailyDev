import { describe, expect, it } from 'vitest';
import type { DifficultyLevel } from '@/game/difficulty';
import { createRng } from '@/game/rng';
import { iceCream } from './iceCream';

const LAYERS = { 1: 3, 2: 4, 3: 5, 4: 6, 5: 7 } as const;
const LEVELS = [1, 2, 3, 4, 5] as DifficultyLevel[];

describe('iceCream', () => {
  it('한 문제의 후보는 서로 다른 3개이고, 모든 층이 그 안에 있다', () => {
    for (const level of LEVELS) {
      for (let seed = 0; seed < 300; seed++) {
        const q = iceCream.generate(createRng(seed), level);
        expect(q.layers).toHaveLength(LAYERS[level]);
        expect(q.choices).toHaveLength(3);
        expect(new Set(q.choices).size).toBe(3);
        for (const f of q.layers) expect(q.choices).toContain(f);
      }
    }
  });

  it('같은 seed면 같은 문제', () => {
    expect(iceCream.generate(createRng(9), 5)).toEqual(iceCream.generate(createRng(9), 5));
  });

  it('순서와 개수가 모두 같아야 정답', () => {
    const q = { kind: 'iceCream', layers: ['mint', 'mango', 'mint'], choices: [] } as never;
    expect(iceCream.check(q, ['mint', 'mango', 'mint'])).toBe(true);
    expect(iceCream.check(q, ['mango', 'mint', 'mint'])).toBe(false);
    expect(iceCream.check(q, ['mint', 'mango'])).toBe(false);
    expect(iceCream.check(q, ['mint', 'mango', 'mint', 'mint'])).toBe(false);
  });
});
