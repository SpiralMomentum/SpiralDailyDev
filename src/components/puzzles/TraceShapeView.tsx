'use client';

import { useRef, useState } from 'react';
import type { TraceShapeQ } from '@/game/puzzles/types';
import type { PuzzleViewProps } from './NumberOrderView';

const round3 = (n: number): number => Math.round(n * 1000) / 1000;

export function TraceShapeView({ question, onAnswer }: PuzzleViewProps<TraceShapeQ>) {
  const areaRef = useRef<HTMLDivElement>(null);
  const pointsRef = useRef<[number, number][]>([]);
  const drawingRef = useRef(false);
  const doneRef = useRef(false);
  const [stroke, setStroke] = useState<[number, number][]>([]);

  const toNormalized = (clientX: number, clientY: number): [number, number] => {
    const r = areaRef.current!.getBoundingClientRect();
    return [round3((clientX - r.left) / r.width), round3((clientY - r.top) / r.height)];
  };

  const add = (clientX: number, clientY: number) => {
    pointsRef.current = [...pointsRef.current, toNormalized(clientX, clientY)];
    setStroke(pointsRef.current);
  };

  return (
    <div
      ref={areaRef}
      data-hit
      data-trace-area
      className="relative mx-auto aspect-square w-full max-w-[480px] touch-none rounded-2xl border-2 border-slate-300 bg-white select-none"
      onPointerDown={(e) => {
        if (doneRef.current) return;
        e.currentTarget.setPointerCapture?.(e.pointerId);
        drawingRef.current = true;
        pointsRef.current = [];
        add(e.clientX, e.clientY);
      }}
      onPointerMove={(e) => {
        if (drawingRef.current && !doneRef.current) add(e.clientX, e.clientY);
      }}
      onPointerUp={(e) => {
        if (!drawingRef.current || doneRef.current) return;
        add(e.clientX, e.clientY);
        drawingRef.current = false;
        doneRef.current = true;
        onAnswer(pointsRef.current);
      }}
      onPointerCancel={() => {
        drawingRef.current = false;
        pointsRef.current = [];
        setStroke([]);
      }}
    >
      <svg viewBox="0 0 1 1" className="absolute inset-0 size-full" aria-hidden="true">
        <polygon
          points={question.path.map((p) => p.join(',')).join(' ')}
          fill="none"
          stroke="#334155"
          strokeWidth={4}
          strokeDasharray="10 8"
          strokeLinejoin="round"
          vectorEffect="non-scaling-stroke"
        />
        {stroke.length > 1 && (
          <polyline
            points={stroke.map((p) => p.join(',')).join(' ')}
            fill="none"
            stroke="#1d4ed8"
            strokeWidth={6}
            strokeLinecap="round"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />
        )}
      </svg>
    </div>
  );
}
