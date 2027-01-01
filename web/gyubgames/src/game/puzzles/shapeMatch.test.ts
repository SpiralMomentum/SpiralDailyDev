import { describe, expect, it } from 'vitest';
import { createRng } from '@/game/rng';
import { shapeMatch } from './shapeMatch';

describe('shapeMatch', () => {
  it('같은 seed·레벨이면 같은 문제', () => {
    expect(shapeMatch.generate(createRng(1), 4)).toEqual(shapeMatch.generate(createRng(1), 4));
  });

  it('레벨별 쌍 수', () => {
    expect(shapeMatch.generate(createRng(1), 1).items).toHaveLength(2);
    expect(shapeMatch.generate(createRng(1), 2).items).toHaveLength(3);
    expect(shapeMatch.generate(createRng(1), 3).items).toHaveLength(4);
    expect(shapeMatch.generate(createRng(1), 4).items).toHaveLength(5);
    expect(shapeMatch.generate(createRng(1), 5).slots).toHaveLength(6);
  });

  it('id와 모양이 모두 서로 다르고 슬롯은 아이템 모양의 순열이다', () => {
    for (let seed = 0; seed < 100; seed++) {
      const q = shapeMatch.generate(createRng(seed), 5);
      const ids = [...q.items, ...q.slots].map((x) => x.id);
      expect(new Set(ids).size).toBe(ids.length);
      expect(new Set(q.items.map((i) => i.shape)).size).toBe(q.items.length);
      expect(q.slots.map((s) => s.shape).sort()).toEqual(q.items.map((i) => i.shape).sort());
    }
  });

  const solve = (q: ReturnType<typeof shapeMatch.generate>) =>
    q.items.map((item) => ({
      itemId: item.id,
      slotId: q.slots.find((s) => s.shape === item.shape)!.id,
    }));

  it('모든 쌍을 같은 모양에 매칭하면 정답', () => {
    const q = shapeMatch.generate(createRng(7), 4);
    expect(shapeMatch.check(q, solve(q))).toBe(true);
    expect(shapeMatch.check(q, [...solve(q)].reverse())).toBe(true);
  });

  it('하나라도 틀리거나 빠지거나 중복되면 오답', () => {
    const q = shapeMatch.generate(createRng(7), 4);
    const right = solve(q);
    const swapped = [
      { ...right[0], slotId: right[1].slotId },
      { ...right[1], slotId: right[0].slotId },
      ...right.slice(2),
    ];
    expect(shapeMatch.check(q, swapped)).toBe(false);
    expect(shapeMatch.check(q, right.slice(1))).toBe(false);
    expect(shapeMatch.check(q, [...right, right[0]])).toBe(false);
    expect(shapeMatch.check(q, [right[0], right[0], ...right.slice(2)])).toBe(false);
    expect(shapeMatch.check(q, [{ itemId: 'nope', slotId: 'nope' }, ...right.slice(1)])).toBe(false);
  });
});
