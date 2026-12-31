'use client';

import { useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import type { TraceShapeQ } from '@/game/puzzles/types';
import type { PuzzleViewProps } from './NumberOrderView';

const round3 = (n: number): number => Math.round(n * 1000) / 1000;

/** 검사기의 최소 점 수와 같다. 이보다 적게 찍힌 획은 제출하지 않는다. */
const MIN_POINTS = 30;
/** 정규화 좌표 기준 최소 경로 길이. 우연한 탭과 너무 일찍 뗀 손가락을 거른다. */
const MIN_PATH_LENGTH = 0.3;

const pathLength = (pts: readonly (readonly [number, number])[]): number =>
  pts.reduce((sum, p, i) => (i === 0 ? 0 : sum + Math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1])), 0);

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

  const add = (points: readonly { clientX: number; clientY: number }[]) => {
    pointsRef.current = [...pointsRef.current, ...points.map((p) => toNormalized(p.clientX, p.clientY))];
    setStroke(pointsRef.current);
  };

  /** 빠른 획은 합쳐진 이벤트에 중간 점이 들어 있다. 없으면 이벤트 자신만 쓴다. */
  const samplesOf = (e: PointerEvent<HTMLElement>): readonly { clientX: number; clientY: number }[] => {
    const coalesced = e.nativeEvent.getCoalescedEvents?.() ?? [];
    return coalesced.length > 0 ? coalesced : [e];
  };

  const reset = () => {
    drawingRef.current = false;
    pointsRef.current = [];
    setStroke([]);
  };

  return (
    <div
      ref={areaRef}
      data-hit
      data-trace-area
      className="relative mx-auto aspect-square w-full max-w-[480px] touch-none rounded-2xl border-2 border-slate-300 bg-white select-none"
      onPointerDown={(e) => {
        if (doneRef.current || !e.isPrimary) return;
        e.currentTarget.setPointerCapture?.(e.pointerId);
        drawingRef.current = true;
        pointsRef.current = [];
        add([e]);
      }}
      onPointerMove={(e) => {
        if (drawingRef.current && !doneRef.current && e.isPrimary) add(samplesOf(e));
      }}
      onPointerUp={(e) => {
        if (!drawingRef.current || doneRef.current || !e.isPrimary) return;
        add([e]);
        drawingRef.current = false;
        if (pointsRef.current.length < MIN_POINTS || pathLength(pointsRef.current) < MIN_PATH_LENGTH) {
          reset(); // 너무 짧은 획은 실수로 세지 않고 다시 그리게 한다.
          return;
        }
        doneRef.current = true;
        onAnswer(pointsRef.current);
      }}
      onPointerCancel={reset}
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
