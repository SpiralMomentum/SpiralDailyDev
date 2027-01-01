import { describe, expect, it } from 'vitest';
import { createRng } from '@/game/rng';
import { memoryGrid } from './memoryGrid';

describe('memoryGrid', () => {
  it('같은 seed·레벨이면 같은 문제', () => {
    expect(memoryGrid.generate(createRng(1), 3)).toEqual(memoryGrid.generate(createRng(1), 3));
  });

  it('레벨표 값을 따른다', () => {
    const q1 = memoryGrid.generate(createRng(1), 1);
    expect([q1.size, q1.targets.length, q1.showMs]).toEqual([3, 2, 2500]);
    const q2 = memoryGrid.generate(createRng(1), 2);
    expect([q2.size, q2.targets.length, q2.showMs]).toEqual([4, 4, 2000]);
    const q3 = memoryGrid.generate(createRng(1), 3);
    expect([q3.size, q3.targets.length, q3.showMs]).toEqual([5, 6, 1500]);
    const q4 = memoryGrid.generate(createRng(1), 4);
    expect([q4.size, q4.targets.length, q4.showMs]).toEqual([5, 8, 1200]);
    const q5 = memoryGrid.generate(createRng(1), 5);
    expect([q5.size, q5.targets.length, q5.showMs]).toEqual([6, 10, 1000]);
  });

  it('목표는 서로 다르고 칸 범위 안에 있다', () => {
    for (let seed = 0; seed < 100; seed++) {
      const q = memoryGrid.generate(createRng(seed), 5);
      expect(new Set(q.targets).size).toBe(q.targets.length);
      for (const t of q.targets) {
        expect(Number.isInteger(t)).toBe(true);
        expect(t).toBeGreaterThanOrEqual(0);
        expect(t).toBeLessThan(q.size * q.size);
      }
    }
  });

  it('정답은 순서 무관, 중복은 오답', () => {
    const q = memoryGrid.generate(createRng(5), 2);
    expect(q.targets).toHaveLength(4);
    expect(memoryGrid.check(q, [...q.targets].reverse())).toBe(true);
    expect(memoryGrid.check(q, [q.targets[0], q.targets[0], q.targets[1]])).toBe(false);
  });

  it('빠지거나 많거나 다른 칸이면 오답', () => {
    const q = memoryGrid.generate(createRng(5), 2);
    expect(memoryGrid.check(q, q.targets.slice(1))).toBe(false);
    expect(memoryGrid.check(q, [...q.targets, 99])).toBe(false);
    const other = [...q.targets];
    other[0] = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15].find((c) => !q.targets.includes(c))!;
    expect(memoryGrid.check(q, other)).toBe(false);
  });
});
