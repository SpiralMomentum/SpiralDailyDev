import { describe, expect, it } from 'vitest';
import { DIFFICULTY_RULES, isDifficultyLevel } from './difficulty';

describe('difficulty', () => {
  it('난이도 규칙 값', () => {
    expect(DIFFICULTY_RULES).toEqual({
      1: { timeLimitMs: 180_000, maxMistakes: 5, minAnswerMs: 300 },
      2: { timeLimitMs: 150_000, maxMistakes: 4, minAnswerMs: 300 },
      3: { timeLimitMs: 120_000, maxMistakes: 3, minAnswerMs: 300 },
      4: { timeLimitMs: 90_000, maxMistakes: 3, minAnswerMs: 300 },
      5: { timeLimitMs: 60_000, maxMistakes: 2, minAnswerMs: 300 },
    });
  });
  it('isDifficultyLevel', () => {
    expect([1, 5].every(isDifficultyLevel)).toBe(true);
    expect([0, 6, 2.5, '3', null].some(isDifficultyLevel)).toBe(false);
  });
});
