import type { DifficultyLevel } from '@/game/difficulty';
import type { MemoryGridA, MemoryGridQ, PuzzleDefinition } from './types';

const RULES: Record<DifficultyLevel, { size: number; count: number; showMs: number }> = {
  1: { size: 3, count: 2, showMs: 2500 },
  2: { size: 4, count: 4, showMs: 2000 },
  3: { size: 5, count: 6, showMs: 1500 },
  4: { size: 5, count: 8, showMs: 1200 },
  5: { size: 6, count: 10, showMs: 1000 },
};

export const memoryGrid: PuzzleDefinition<MemoryGridQ, MemoryGridA> = {
  kind: 'memoryGrid',

  generate(rng, level) {
    const { size, count, showMs } = RULES[level];
    const cells = rng.shuffle(Array.from({ length: size * size }, (_, i) => i));
    return { kind: 'memoryGrid', size, targets: cells.slice(0, count), showMs };
  },

  check(question, answer) {
    const targets = new Set(question.targets);
    const given = new Set(answer);
    return (
      answer.length === question.targets.length &&
      given.size === answer.length &&
      answer.every((c) => targets.has(c))
    );
  },
};
