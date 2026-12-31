export type DifficultyLevel = 1 | 2 | 3 | 4 | 5;

export interface DifficultyRule {
  timeLimitMs: number;
  maxMistakes: number;
  minAnswerMs: number;
}

export const DIFFICULTY_RULES: Record<DifficultyLevel, DifficultyRule> = {
  1: { timeLimitMs: 180_000, maxMistakes: 5, minAnswerMs: 300 },
  2: { timeLimitMs: 150_000, maxMistakes: 4, minAnswerMs: 300 },
  3: { timeLimitMs: 120_000, maxMistakes: 3, minAnswerMs: 300 },
  4: { timeLimitMs: 90_000, maxMistakes: 3, minAnswerMs: 300 },
  5: { timeLimitMs: 60_000, maxMistakes: 2, minAnswerMs: 300 },
};

export function isDifficultyLevel(value: unknown): value is DifficultyLevel {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= 5;
}
