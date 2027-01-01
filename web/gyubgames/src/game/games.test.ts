import { describe, expect, it } from 'vitest';
import { GAME_IDS, GAME_KINDS } from './games';
import { solveOneStroke } from './puzzles/oneStroke.solver';
import { generateQuestion, scoreRun } from './run';

describe('게임별 문제', () => {
  it('각 게임은 자기 퍼즐만 낸다', () => {
    for (const game of GAME_IDS) {
      for (let i = 0; i < 200; i++) expect(GAME_KINDS[game]).toContain(generateQuestion(3, 2, i, game).kind);
    }
  });

  it('새 게임도 기록을 다시 계산해 점수를 낸다', () => {
    for (const game of ['ice-cream-stack', 'one-stroke'] as const) {
      const log = [0, 1, 2].map((index) => {
        const q = generateQuestion(8, 3, index, game);
        const answer = q.kind === 'iceCream' ? q.layers : q.kind === 'oneStroke' ? solveOneStroke(q) : null;
        return { index, answer, atMs: (index + 1) * 1000 };
      });
      expect(scoreRun(8, 3, log, game)).toMatchObject({ valid: true, score: 3 });
      expect(scoreRun(8, 3, log)).toMatchObject({ correct: 0 }); // 다른 게임의 답은 통하지 않는다
    }
  });

  it('모르는 게임이면 거부한다', () => {
    expect(scoreRun(1, 1, [], 'toString' as never)).toMatchObject({ valid: false, reason: 'malformed' });
  });
});
