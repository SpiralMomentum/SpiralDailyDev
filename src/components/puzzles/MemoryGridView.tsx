'use client';

import { useEffect, useState } from 'react';
import type { MemoryGridQ } from '@/game/puzzles/types';
import type { PuzzleViewProps } from './NumberOrderView';
import { tapProps } from './tap';

export function MemoryGridView({ question, onAnswer }: PuzzleViewProps<MemoryGridQ>) {
  const [showing, setShowing] = useState(true);
  const [picked, setPicked] = useState<number[]>([]);

  useEffect(() => {
    const id = setTimeout(() => setShowing(false), question.showMs);
    return () => clearTimeout(id);
  }, [question.showMs]);

  const pick = (cell: number) => {
    if (showing || picked.length >= question.targets.length || picked.includes(cell)) return;
    const next = [...picked, cell];
    setPicked(next);
    if (next.length === question.targets.length) onAnswer(next);
  };

  return (
    <div
      className="mx-auto grid aspect-square w-full max-w-[480px] gap-2"
      style={{ gridTemplateColumns: `repeat(${question.size}, minmax(0, 1fr))` }}
    >
      {Array.from({ length: question.size * question.size }, (_, cell) => {
        const lit = showing ? question.targets.includes(cell) : picked.includes(cell);
        return (
          <button
            key={cell}
            type="button"
            data-hit
            data-cell={cell}
            data-lit={lit}
            className={`min-h-12 min-w-12 touch-none rounded-xl border-4 select-none ${
              lit ? 'border-slate-900 bg-amber-300 ring-4 ring-amber-600' : 'border-slate-500 bg-white'
            }`}
            {...tapProps(() => pick(cell))}
          />
        );
      })}
    </div>
  );
}
