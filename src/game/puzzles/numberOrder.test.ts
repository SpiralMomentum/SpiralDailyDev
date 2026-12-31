import { describe, expect, it } from 'vitest';
import { createRng } from '@/game/rng';
import type { DifficultyLevel } from '@/game/difficulty';
import { numberOrder } from './numberOrder';

const LEVELS: DifficultyLevel[] = [1, 2, 3, 4, 5];

describe('numberOrder', () => {
  it('같은 seed·레벨이면 같은 문제', () => {
    expect(numberOrder.generate(createRng(1), 3)).toEqual(numberOrder.generate(createRng(1), 3));
  });

  it('레벨별 개수', () => {
    expect(numberOrder.generate(createRng(1), 1).tiles).toHaveLength(4);
    expect(numberOrder.generate(createRng(1), 2).tiles).toHaveLength(6);
    expect(numberOrder.generate(createRng(1), 3).tiles).toHaveLength(9);
    expect(numberOrder.generate(createRng(1), 4).tiles).toHaveLength(12);
    expect(numberOrder.generate(createRng(1), 5).tiles).toHaveLength(16);
  });

  it('값은 1..n을 한 번씩 쓴다', () => {
    const q = numberOrder.generate(createRng(3), 4);
    expect(q.tiles.map((t) => t.value).sort((a, b) => a - b)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
  });

  it('타일이 겹치지 않고 여백을 둔 0~1 안에 있다 (모든 레벨, 여러 seed)', () => {
    for (const level of LEVELS) {
      for (let seed = 0; seed < 200; seed++) {
        const { tiles } = numberOrder.generate(createRng(seed), level);
        for (const t of tiles) {
          expect(t.x).toBeGreaterThanOrEqual(0.1);
          expect(t.x).toBeLessThanOrEqual(0.9);
          expect(t.y).toBeGreaterThanOrEqual(0.1);
          expect(t.y).toBeLessThanOrEqual(0.9);
        }
        for (let i = 0; i < tiles.length; i++) {
          for (let j = i + 1; j < tiles.length; j++) {
            const d = Math.hypot(tiles[i].x - tiles[j].x, tiles[i].y - tiles[j].y);
            expect(d).toBeGreaterThanOrEqual(0.18);
          }
        }
      }
    }
  });

  it('JSON 직렬화해도 그대로다', () => {
    const q = numberOrder.generate(createRng(2), 5);
    expect(JSON.parse(JSON.stringify(q))).toEqual(q);
  });

  it('정답/오답 판정', () => {
    const q = numberOrder.generate(createRng(1), 1);
    expect(numberOrder.check(q, [1, 2, 3, 4])).toBe(true);
    expect(numberOrder.check(q, [1, 3, 2, 4])).toBe(false);
    expect(numberOrder.check(q, [1, 2, 3])).toBe(false);
    expect(numberOrder.check(q, [1, 2, 3, 4, 5])).toBe(false);
  });
});
