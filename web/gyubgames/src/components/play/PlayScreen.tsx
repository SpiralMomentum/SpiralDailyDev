'use client';

import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { DIFFICULTY_RULES, type DifficultyLevel } from '@/game/difficulty';
import type { GameId } from '@/game/games';
import { checkAnswer } from '@/game/puzzles/registry';
import { initRun, runReducer } from '@/game/run';
import { getBrowserStorage, loadLocal, recordBest, recordLast, saveLocal, scoresOf } from '@/lib/localStore';
import { PuzzleView } from '@/components/puzzles/PuzzleView';
import { Hud } from './Hud';
import { ResultView } from './ResultView';

const TICK_MS = 250;
const FEEDBACK_MS = 400;

export interface PlayScreenProps {
  game?: GameId;
  level: DifficultyLevel;
  seed: number;
  /** 테스트에서 주입한다. 기본값은 performance.now. */
  now?: () => number;
  onRetry?: () => void;
}

const defaultNow = () => performance.now();

export function PlayScreen({ game = 'brain-puzzle', level, seed, now = defaultNow, onRetry }: PlayScreenProps) {
  const t = useTranslations('Game');
  const [state, dispatch] = useReducer(runReducer, undefined, () => initRun(seed, level, game));
  const [feedback, setFeedback] = useState<'correct' | 'wrong' | null>(null);
  // 기억 단계가 끝난(recall) 문제의 번호. 문제가 바뀌면 자동으로 show로 돌아간다.
  const [recallIndex, setRecallIndex] = useState<number | null>(null);
  const startRef = useRef<number | null>(null);
  const [previous] = useState(() => {
    const data = scoresOf(loadLocal(getBrowserStorage()), game);
    return { best: data.bestByLevel[level], last: data.lastByLevel[level] };
  });

  const elapsed = useCallback(() => {
    if (startRef.current === null) startRef.current = now();
    return now() - startRef.current;
  }, [now]);

  const ended = state.ended;

  // 시간 흐름: 판이 끝나면 interval과 리스너를 모두 정리한다.
  useEffect(() => {
    if (ended) return;
    elapsed(); // 시작 시각 확정
    const tick = () => dispatch({ type: 'tick', atMs: elapsed() });
    const id = setInterval(tick, TICK_MS);
    const onVisible = () => {
      if (document.visibilityState !== 'hidden') tick();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      clearInterval(id);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [ended, elapsed]);

  // 피드백 0.4초 후 다음 문제로.
  useEffect(() => {
    if (!feedback || ended) return;
    const id = setTimeout(() => setFeedback(null), FEEDBACK_MS);
    return () => clearTimeout(id);
  }, [feedback, ended]);

  // 결과 직후 최고 기록과 직전 점수 저장(멱등).
  useEffect(() => {
    if (!ended) return;
    const storage = getBrowserStorage();
    const score = state.correct;
    saveLocal(storage, recordLast(recordBest(loadLocal(storage), level, score, game), level, score, game));
  }, [ended, game, level, state.correct]);

  const onAnswer = (answer: unknown) => {
    if (feedback || ended) return;
    const atMs = elapsed();
    setFeedback(checkAnswer(state.question, answer) ? 'correct' : 'wrong');
    dispatch({ type: 'answer', answer, atMs });
  };

  if (ended) {
    const score = state.correct;
    return (
      <main className="mx-auto w-full max-w-3xl px-[10px] pb-4 pt-1 sm:px-4">
        <ResultView
          game={game}
          score={score}
          reason={ended}
          previousLast={previous.last}
          previousBest={previous.best}
          onRetry={onRetry ?? (() => window.location.reload())}
        />
      </main>
    );
  }

  const rule = DIFFICULTY_RULES[level];
  const q = state.question;
  const howTo =
    q.kind === 'memoryGrid'
      ? recallIndex === state.index
        ? 'memoryGridRecall'
        : 'memoryGridShow'
      : q.kind;
  return (
    <main className="mx-auto w-full max-w-3xl px-[10px] pb-4 pt-1 sm:px-4">
      <Hud
        remainingMs={rule.timeLimitMs - state.elapsedMs}
        livesLeft={rule.maxMistakes - state.mistakes}
        correct={state.correct}
      />
      <p data-testid="how-to" className="mb-2 text-center text-xl font-semibold text-ink-soft">
        {t(`howTo.${howTo}`)}
      </p>
      {feedback ? (
        <p
          role="status"
          className={`card mx-auto flex aspect-square w-full max-w-[480px] items-center justify-center border-4 border-current text-5xl font-bold ${
            feedback === 'correct' ? 'text-good' : 'text-bad'
          }`}
        >
          {t(feedback)}
        </p>
      ) : (
        <PuzzleView
          key={state.index}
          question={state.question}
          onAnswer={onAnswer}
          onPhaseChange={() => setRecallIndex(state.index)}
        />
      )}
    </main>
  );
}
