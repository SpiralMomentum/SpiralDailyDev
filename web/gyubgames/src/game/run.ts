import { DIFFICULTY_RULES, isDifficultyLevel, type DifficultyLevel } from './difficulty';
import { GAME_KINDS, type GameId } from './games';
import { PUZZLES, checkAnswer } from './puzzles/registry';
import type { Question } from './puzzles/types';
import { createRng, deriveSeed } from './rng';

const DEFAULT_GAME: GameId = 'brain-puzzle';

/** 서버 재생 비용 상한. */
const MAX_LOG_ENTRIES = 2000;
/** 최소 간격 미만으로 제출된 답이 이 수 이상이면 부정으로 본다. */
const TOO_FAST_LIMIT = 3;

export interface AnswerEntry {
  index: number;
  answer: unknown;
  /** 판 시작부터 경과 ms */
  atMs: number;
}

export type EndReason = 'time' | 'mistakes';

export interface RunState {
  game: GameId;
  seed: number;
  level: DifficultyLevel;
  index: number;
  question: Question;
  log: AnswerEntry[];
  correct: number;
  mistakes: number;
  elapsedMs: number;
  ended: EndReason | null;
}

export type RunAction =
  | { type: 'answer'; answer: unknown; atMs: number }
  | { type: 'tick'; atMs: number };

/** 문제는 index만으로 결정된다. 이전 답과 무관하다. */
export function generateQuestion(
  seed: number,
  level: DifficultyLevel,
  index: number,
  game: GameId = DEFAULT_GAME,
): Question {
  const rng = createRng(deriveSeed(seed, index));
  const kind = rng.pick(GAME_KINDS[game]);
  return PUZZLES[kind].generate(rng, level) as Question;
}

export function initRun(seed: number, level: DifficultyLevel, game: GameId = DEFAULT_GAME): RunState {
  return {
    game,
    seed,
    level,
    index: 0,
    question: generateQuestion(seed, level, 0, game),
    log: [],
    correct: 0,
    mistakes: 0,
    elapsedMs: 0,
    ended: null,
  };
}

export function runReducer(state: RunState, action: RunAction): RunState {
  if (state.ended) return state;
  if (!Number.isFinite(action.atMs) || action.atMs < 0) return state;
  const rule = DIFFICULTY_RULES[state.level];

  if (action.type === 'tick') {
    if (action.atMs >= rule.timeLimitMs) {
      return { ...state, elapsedMs: rule.timeLimitMs, ended: 'time' };
    }
    return action.atMs > state.elapsedMs ? { ...state, elapsedMs: action.atMs } : state;
  }

  const last = state.log[state.log.length - 1];
  if (last && action.atMs < last.atMs) return state;
  if (action.atMs >= rule.timeLimitMs) {
    return { ...state, elapsedMs: rule.timeLimitMs, ended: 'time' };
  }

  const ok = checkAnswer(state.question, action.answer);
  const correct = state.correct + (ok ? 1 : 0);
  const mistakes = state.mistakes + (ok ? 0 : 1);
  const index = state.index + 1;
  return {
    ...state,
    index,
    question: generateQuestion(state.seed, state.level, index, state.game),
    log: [...state.log, { index: state.index, answer: action.answer, atMs: action.atMs }],
    correct,
    mistakes,
    elapsedMs: Math.max(state.elapsedMs, action.atMs),
    ended: mistakes >= rule.maxMistakes ? 'mistakes' : null,
  };
}

export interface ScoreResult {
  valid: boolean;
  reason?: 'order' | 'tooFast' | 'overTime' | 'malformed';
  score: number;
  correct: number;
  mistakes: number;
}

const reject = (
  reason: NonNullable<ScoreResult['reason']>,
  correct = 0,
  mistakes = 0,
): ScoreResult => ({ valid: false, reason, score: 0, correct, mistakes });

const isWellFormedEntry = (e: unknown): e is AnswerEntry => {
  if (typeof e !== 'object' || e === null) return false;
  const r = e as Record<string, unknown>;
  return (
    'answer' in r &&
    typeof r.index === 'number' &&
    Number.isInteger(r.index) &&
    typeof r.atMs === 'number' &&
    Number.isFinite(r.atMs) &&
    r.atMs >= 0
  );
};

/** every()는 희소 배열의 빈 칸을 건너뛰므로 인덱스로 직접 순회한다. */
function allEntriesWellFormed(log: readonly unknown[]): boolean {
  for (let i = 0; i < log.length; i++) {
    if (!isWellFormedEntry(log[i])) return false;
  }
  return true;
}

/** 서버가 클라이언트 로그를 처음부터 재생해 점수를 다시 계산한다. 어떤 입력에도 던지지 않는다. */
export function scoreRun(
  seed: number,
  level: DifficultyLevel,
  log: AnswerEntry[],
  game: GameId = DEFAULT_GAME,
): ScoreResult {
  if (
    typeof seed !== 'number' ||
    !Number.isFinite(seed) ||
    !isDifficultyLevel(level) ||
    !Object.hasOwn(GAME_KINDS, game) ||
    !Array.isArray(log) ||
    log.length > MAX_LOG_ENTRIES ||
    !allEntriesWellFormed(log)
  ) {
    return reject('malformed');
  }

  const { timeLimitMs, minAnswerMs } = DIFFICULTY_RULES[level];
  let state = initRun(seed, level, game);
  let prevAt = 0;
  let tooFast = 0;

  for (let i = 0; i < log.length; i++) {
    const entry = log[i];
    const fail = (r: NonNullable<ScoreResult['reason']>) =>
      reject(r, state.correct, state.mistakes);

    if (state.ended || entry.index !== i || entry.atMs < prevAt) return fail('order');
    if (entry.atMs >= timeLimitMs) return fail('overTime');
    if (entry.atMs - prevAt < minAnswerMs && ++tooFast >= TOO_FAST_LIMIT) return fail('tooFast');

    state = runReducer(state, { type: 'answer', answer: entry.answer, atMs: entry.atMs });
    prevAt = entry.atMs;
  }

  return { valid: true, score: state.correct, correct: state.correct, mistakes: state.mistakes };
}
