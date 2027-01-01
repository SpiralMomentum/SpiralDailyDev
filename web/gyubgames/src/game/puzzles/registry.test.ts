import { describe, expect, it } from 'vitest';
import { createRng } from '@/game/rng';
import { PUZZLES, checkAnswer } from './registry';
import type { PuzzleKind } from './types';

const KINDS: PuzzleKind[] = ['numberOrder', 'memoryGrid', 'shapeMatch', 'traceShape', 'iceCream', 'oneStroke'];

describe('registry', () => {
  it('모든 종류가 등록되어 있고 kind가 일치한다', () => {
    for (const k of KINDS) expect(PUZZLES[k].kind).toBe(k);
  });

  it('생성된 문제는 kind를 갖고 JSON 직렬화가 보존된다', () => {
    for (const k of KINDS) {
      const q = PUZZLES[k].generate(createRng(11), 3);
      expect(q.kind).toBe(k);
      expect(JSON.parse(JSON.stringify(q))).toEqual(q);
    }
  });

  it('잘못된 형태의 답은 예외 없이 false', () => {
    const bads: unknown[] = [
      null, undefined, 'x', 0, NaN, {}, [], [null], [[1, 2]], [{}], [{ itemId: 1, slotId: 2 }],
      [NaN], [Infinity], [['a', 'b']], [[NaN, 0]], { length: 5 }, [1.5], [-1], new Array(100000).fill(1),
    ];
    for (const k of KINDS) {
      const q = PUZZLES[k].generate(createRng(1), 1);
      for (const bad of bads) expect(checkAnswer(q, bad)).toBe(false);
    }
  });

  it('올바른 형태의 정답은 true', () => {
    const q = PUZZLES.numberOrder.generate(createRng(1), 1);
    expect(checkAnswer(q, [1, 2, 3, 4])).toBe(true);
    const m = PUZZLES.memoryGrid.generate(createRng(1), 1);
    expect(checkAnswer(m, m.targets)).toBe(true);
  });

  it('JSON을 거친 답도 판정된다', () => {
    const m = PUZZLES.memoryGrid.generate(createRng(1), 1);
    expect(checkAnswer(m, JSON.parse(JSON.stringify(m.targets)))).toBe(true);
  });
});
