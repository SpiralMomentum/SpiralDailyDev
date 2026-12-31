import { describe, expect, it } from 'vitest';
import { DIFFICULTY_RULES, type DifficultyLevel } from './difficulty';
import type { PuzzleKind, Question } from './puzzles/types';
import { generateQuestion, initRun, runReducer, scoreRun, type AnswerEntry } from './run';

const solve = (q: Question): unknown => {
  switch (q.kind) {
    case 'numberOrder':
      return [...q.tiles].sort((a, b) => a.value - b.value).map((t) => t.value);
    case 'memoryGrid':
      return [...q.targets];
    case 'shapeMatch':
      return q.items.map((item) => ({
        itemId: item.id,
        slotId: q.slots.find((s) => s.shape === item.shape)!.id,
      }));
    case 'traceShape': {
      const pts: [number, number][] = [];
      q.path.forEach((a, i) => {
        const b = q.path[(i + 1) % q.path.length];
        for (let s = 0; s < 20; s++) {
          const t = s / 20;
          pts.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
        }
      });
      return pts;
    }
  }
};

const playCorrect = (seed: number, level: DifficultyLevel, n: number, gapMs = 1000) => {
  let s = initRun(seed, level);
  for (let i = 0; i < n; i++) {
    s = runReducer(s, { type: 'answer', answer: solve(s.question), atMs: (i + 1) * gapMs });
  }
  return s;
};

describe('generateQuestion', () => {
  it('재현된다', () => {
    expect(generateQuestion(42, 3, 7)).toEqual(generateQuestion(42, 3, 7));
  });
  it('golden: generateQuestion(42, 1, 0)', () => {
    expect(generateQuestion(42, 1, 0)).toEqual({
      kind: 'shapeMatch',
      items: [
        { id: 'item-0', shape: 'diamond' },
        { id: 'item-1', shape: 'triangle' },
      ],
      slots: [
        { id: 'slot-0', shape: 'triangle' },
        { id: 'slot-1', shape: 'diamond' },
      ],
    });
  });
  it('20문제 안에 4종이 모두 나온다 (seed 1~20 모두)', () => {
    for (let seed = 1; seed <= 20; seed++) {
      const kinds = new Set<PuzzleKind>();
      for (let i = 0; i < 20; i++) kinds.add(generateQuestion(seed, 3, i).kind);
      expect(kinds.size, `seed ${seed}`).toBe(4);
    }
  });
});

describe('runReducer', () => {
  it('정답 5개 후 상태', () => {
    const s = playCorrect(42, 1, 5);
    expect(s.correct).toBe(5);
    expect(s.index).toBe(5);
    expect(s.log).toHaveLength(5);
    expect(s.ended).toBeNull();
  });
  it('오답이 maxMistakes에 도달하면 mistakes로 끝난다', () => {
    let s = initRun(42, 5);
    s = runReducer(s, { type: 'answer', answer: [], atMs: 1000 });
    s = runReducer(s, { type: 'answer', answer: [], atMs: 2000 });
    expect(s.ended).toBe('mistakes');
    expect(runReducer(s, { type: 'answer', answer: [], atMs: 3000 })).toBe(s);
  });
  it('tick이 제한 시간을 넘으면 time으로 끝난다 (백그라운드 복귀)', () => {
    expect(runReducer(initRun(42, 5), { type: 'tick', atMs: 600_000 }).ended).toBe('time');
  });
  it('tick은 경과 시간만 갱신한다', () => {
    const s = runReducer(initRun(42, 5), { type: 'tick', atMs: 5000 });
    expect(s.elapsedMs).toBe(5000);
    expect(s.ended).toBeNull();
  });
  it('제한 시간 이후 답은 기록되지 않는다', () => {
    const s0 = initRun(42, 5);
    const s = runReducer(s0, { type: 'answer', answer: solve(s0.question), atMs: 60_000 });
    expect(s.log).toHaveLength(0);
    expect(s.ended).toBe('time');
  });
  it('직전 기록보다 이른 atMs는 무시한다', () => {
    const s = playCorrect(42, 2, 2);
    expect(runReducer(s, { type: 'answer', answer: solve(s.question), atMs: 1500 })).toBe(s);
  });
  it('입력 상태를 바꾸지 않는다', () => {
    const s0 = initRun(42, 2);
    const snap = JSON.stringify(s0);
    runReducer(s0, { type: 'answer', answer: solve(s0.question), atMs: 1000 });
    expect(JSON.stringify(s0)).toBe(snap);
  });
});

describe('scoreRun', () => {
  it('reducer 결과와 scoreRun 재계산이 같다', () => {
    const s = playCorrect(42, 2, 12);
    expect(scoreRun(42, 2, s.log)).toEqual({ valid: true, score: 12, correct: 12, mistakes: 0 });
  });
  it('오답이 섞인 판도 reducer와 같다', () => {
    let s = initRun(7, 1);
    s = runReducer(s, { type: 'answer', answer: solve(s.question), atMs: 1000 });
    s = runReducer(s, { type: 'answer', answer: [], atMs: 2000 });
    s = runReducer(s, { type: 'answer', answer: solve(s.question), atMs: 3000 });
    expect(scoreRun(7, 1, s.log)).toEqual({ valid: true, score: 2, correct: 2, mistakes: 1 });
  });
  it('조작된 로그 거부, 거부된 판의 점수는 0', () => {
    const { log } = playCorrect(42, 2, 6);
    const badIndex = scoreRun(42, 2, log.map((e, i) => ({ ...e, index: i === 2 ? 5 : e.index })));
    expect(badIndex).toMatchObject({ valid: false, reason: 'order', score: 0, correct: 2 });
    const fast = scoreRun(42, 2, log.map((e, i) => ({ ...e, atMs: (i + 1) * 100 })));
    expect(fast).toMatchObject({ valid: false, reason: 'tooFast', score: 0 });
    const over = scoreRun(42, 2, [...log, { index: 6, answer: [], atMs: 150_000 }]);
    expect(over).toMatchObject({ valid: false, reason: 'overTime', score: 0 });
    expect(scoreRun(42, 2, 'x' as never)).toMatchObject({ valid: false, reason: 'malformed', score: 0 });
  });
  it('atMs 감소는 order', () => {
    const { log } = playCorrect(42, 2, 3);
    const swapped = [log[0], { ...log[1], atMs: 500 }, log[2]];
    expect(scoreRun(42, 2, swapped).reason).toBe('order');
  });
  it('tooFast: 100ms 간격 2개는 허용, 3개는 거부, 정확히 300ms는 허용', () => {
    const { log } = playCorrect(42, 2, 6);
    const withAt = (times: number[]) => log.map((e, i) => ({ ...e, atMs: times[i] }));
    expect(scoreRun(42, 2, withAt([100, 200, 1200, 2200, 3200, 4200])).valid).toBe(true);
    expect(scoreRun(42, 2, withAt([100, 200, 300, 1300, 2300, 3300]))).toMatchObject({
      valid: false,
      reason: 'tooFast',
    });
    expect(scoreRun(42, 2, withAt([300, 600, 900, 1200, 1500, 1800])).valid).toBe(true);
  });
  it('희소 배열도 throw 없이 malformed', () => {
    const { log } = playCorrect(42, 1, 2);
    const sparse = [,] as never;
    const mixed = [log[0], , log[1]] as never;
    expect(scoreRun(42, 1, sparse)).toEqual({ valid: false, reason: 'malformed', score: 0, correct: 0, mistakes: 0 });
    expect(scoreRun(42, 1, mixed)).toMatchObject({ valid: false, reason: 'malformed', score: 0 });
  });
  it('mistakes 도달 후 항목이 있으면 order', () => {
    const log: AnswerEntry[] = [
      { index: 0, answer: [], atMs: 1000 },
      { index: 1, answer: [], atMs: 2000 },
      { index: 2, answer: [], atMs: 3000 },
    ];
    expect(scoreRun(42, 5, log)).toMatchObject({ valid: false, reason: 'order', score: 0, mistakes: 2 });
  });
  it('다른 seed로 재계산하면 점수가 달라진다', () => {
    const { log } = playCorrect(42, 2, 6);
    expect(scoreRun(43, 2, log).score).toBeLessThan(6);
  });
  it('2000개 초과 로그는 malformed', () => {
    const log = Array.from({ length: 2001 }, (_, i) => ({ index: i, answer: [], atMs: i }));
    expect(scoreRun(42, 1, log).reason).toBe('malformed');
  });
  it('어떤 입력에도 예외를 던지지 않는다', () => {
    const bad: unknown[] = [
      null, undefined, 5, {}, [null], [undefined], [1], ['a'], [{}], [[]],
      [{ index: 0, atMs: 1000 }],
      [{ index: 0, answer: [], atMs: NaN }],
      [{ index: 0, answer: [], atMs: Infinity }],
      [{ index: 0, answer: [], atMs: -1 }],
      [{ index: 0.5, answer: [], atMs: 1000 }],
      [{ index: '0', answer: [], atMs: 1000 }],
      [{ index: 0, answer: [], atMs: '1000' }],
    ];
    for (const b of bad) {
      const r = scoreRun(42, 2, b as never);
      expect(r.valid, JSON.stringify(b)).toBe(false);
      expect(r.score).toBe(0);
    }
    expect(scoreRun(NaN, 9 as never, [])).toMatchObject({ valid: false, reason: 'malformed' });
  });
  it('빈 로그는 유효, 점수 0', () => {
    expect(scoreRun(42, 1, [])).toEqual({ valid: true, score: 0, correct: 0, mistakes: 0 });
  });
  it('제한 시간 상수가 시험 전제와 맞다', () => {
    expect(DIFFICULTY_RULES[2].timeLimitMs).toBe(150_000);
  });
});
