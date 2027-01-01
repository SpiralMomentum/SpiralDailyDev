'use client';

import { useEffect, useRef, useState } from 'react';
import type { MemoryGridQ } from '@/game/puzzles/types';
import type { PuzzleViewProps } from './NumberOrderView';
import { tapProps } from './tap';

export type MemoryPhase = 'show' | 'recall';

export function MemoryGridView({
  question,
  onAnswer,
  onPhaseChange,
}: PuzzleViewProps<MemoryGridQ> & { onPhaseChange?: (phase: MemoryPhase) => void }) {
  const [showing, setShowing] = useState(true);
  const [picked, setPicked] = useState<number[]>([]);

  // 부모가 렌더마다 새 콜백을 넘겨도 타이머가 다시 시작되지 않게 ref로 들고 있는다.
  const phaseRef = useRef(onPhaseChange);
  useEffect(() => {
    phaseRef.current = onPhaseChange;
  });

  useEffect(() => {
    const id = setTimeout(() => {
      setShowing(false);
      phaseRef.current?.('recall');
    }, question.showMs);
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
      className={`mx-auto grid aspect-square w-full max-w-[480px] ${question.size >= 6 ? 'gap-[2px] sm:gap-2' : 'gap-2'}`}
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
            className={`tile relative min-h-[48px] min-w-[48px] touch-none select-none ${
              lit ? (showing ? 'tile-lit' : 'tile-done') : ''
            }`}
            {...tapProps(() => pick(cell))}
          />
        );
      })}
    </div>
  );
}
