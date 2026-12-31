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
    <div className="card board relative mx-auto aspect-square w-full max-w-[480px]">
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
            className={`tile tile-round tile-size absolute flex -translate-x-1/2 -translate-y-1/2 touch-none items-center justify-center text-2xl font-bold select-none ${
              isPressed ? 'tile-done' : ''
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
