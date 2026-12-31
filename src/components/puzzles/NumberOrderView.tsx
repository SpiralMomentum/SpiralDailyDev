'use client';

import { useState } from 'react';
import type { NumberOrderQ } from '@/game/puzzles/types';
import { tapProps } from './tap';

export interface PuzzleViewProps<Q> {
  question: Q;
  onAnswer(answer: unknown): void;
}

export function NumberOrderView({ question, onAnswer }: PuzzleViewProps<NumberOrderQ>) {
  const [pressed, setPressed] = useState<number[]>([]);
  const finished =
    pressed.length === question.tiles.length || pressed.some((v, i) => v !== i + 1);

  const press = (value: number) => {
    if (finished || pressed.includes(value)) return;
    const next = [...pressed, value];
    setPressed(next);
    if (value !== next.length || next.length === question.tiles.length) onAnswer(next);
  };

  return (
    <div className="relative mx-auto aspect-square w-full max-w-[480px] rounded-2xl border-2 border-slate-300 bg-slate-50">
      {question.tiles.map((t) => {
        const isPressed = pressed.includes(t.value);
        return (
          <button
            key={t.value}
            type="button"
            data-hit
            data-value={t.value}
            data-pressed={isPressed}
            style={{ left: `${t.x * 100}%`, top: `${t.y * 100}%` }}
            className={`absolute flex size-12 sm:size-14 -translate-x-1/2 -translate-y-1/2 touch-none items-center justify-center rounded-full border-4 text-2xl font-bold select-none ${
              isPressed
                ? 'border-emerald-950 bg-emerald-900 text-white ring-4 ring-emerald-400'
                : 'border-slate-900 bg-white text-slate-900'
            }`}
            {...tapProps(() => press(t.value))}
          >
            {t.value}
          </button>
        );
      })}
    </div>
  );
}
