import { describe, expect, it } from 'vitest';
import type { DifficultyLevel } from '@/game/difficulty';
import { createRng } from '@/game/rng';
import { oneStroke, openMoves } from './oneStroke';
import { solveOneStroke } from './oneStroke.solver';
import type { OneStrokeQ } from './types';

const EDGES = { 1: 4, 2: 6, 3: 8, 4: 11, 5: 14 } as const;
const LEVELS = [1, 2, 3, 4, 5] as DifficultyLevel[];

describe('oneStroke', () => {
  for (const level of LEVELS) {
    it(`레벨 ${level}: 300개 seed 모두 선 개수가 맞고, 풀 수 있고, 선이 점 밖에서 엇갈리지 않는다`, () => {
      for (let seed = 0; seed < 300; seed++) {
        const q = oneStroke.generate(createRng(seed), level);
        expect(q.edges, `seed ${seed}`).toHaveLength(EDGES[level]);
        const keys = new Set(q.edges.map((e) => e.join('-')));
        expect(keys.size).toBe(q.edges.length);
        for (const [a, b] of q.edges) {
          const [ar, ac, br, bc] = [Math.floor(a / q.size), a % q.size, Math.floor(b / q.size), b % q.size];
          expect(Math.max(Math.abs(ar - br), Math.abs(ac - bc))).toBe(1);
          if (ar !== br && ac !== bc) {
            const cross = [ar * q.size + bc, br * q.size + ac].sort((x, y) => x - y).join('-');
            expect(keys.has(cross), `seed ${seed}`).toBe(false);
          }
        }
        // 힌트가 있으면 풀이기는 그 출발점에서만 찾는다.
        expect(oneStroke.check(q, solveOneStroke(q))).toBe(true);
        expect(q.start === null).toBe(level > 2);
        if (level > 1) {
          const nodes = q.edges.flat();
          expect(nodes.some((n) => nodes.filter((m) => m === n).length >= 3), `seed ${seed} 갈림길`).toBe(true);
        }
      }
    });
  }

  const triangle: OneStrokeQ = { kind: 'oneStroke', size: 3, edges: [[0, 1], [0, 3], [1, 3]], start: null };
  it('모든 선을 한 번씩 지나야 정답', () => {
    expect(oneStroke.check(triangle, [0, 1, 3, 0])).toBe(true);
    expect(oneStroke.check(triangle, [1, 0, 3, 1])).toBe(true);
    expect(oneStroke.check(triangle, [0, 1, 3])).toBe(false);
    expect(oneStroke.check(triangle, [0, 1, 0, 3])).toBe(false); // 같은 선 두 번
    expect(oneStroke.check(triangle, [0, 4, 3, 1])).toBe(false); // 없는 선
  });

  it('openMoves는 남은 선으로 갈 수 있는 점만 준다', () => {
    expect(openMoves(triangle, [0])).toEqual([1, 3]);
    expect(openMoves(triangle, [0, 1])).toEqual([3]);
    expect(openMoves(triangle, [0, 1, 3, 0])).toEqual([]);
    expect(openMoves(triangle, [0, 8])).toBeNull();
  });
});
