'use client';

import { useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import { useTranslations } from 'next-intl';
import { openMoves } from '@/game/puzzles/oneStroke';
import type { OneStrokeQ } from '@/game/puzzles/types';
import type { PuzzleViewProps } from './NumberOrderView';

const MARGIN = 0.13;
/** 점 간격에 대한 비율. 손가락이 이 거리 안에 들어오면 그 점에 닿은 것으로 본다. */
const REACH = 0.36;

type Pt = readonly [number, number];

/** 점을 끌어서 잇거나 차례로 눌러서 잇는다. 모두 지나면 정답, 더 갈 곳이 없으면 오답. */
export function OneStrokeView({ question, onAnswer }: PuzzleViewProps<OneStrokeQ>) {
  const t = useTranslations('OneStroke');
  const { size, edges, start } = question;
  const areaRef = useRef<HTMLDivElement>(null);
  const pathRef = useRef<number[]>([]);
  const lastRef = useRef<Pt | null>(null); // 끌기 중 직전 위치. null이면 끌고 있지 않다.
  const doneRef = useRef(false);
  const [path, setPath] = useState<number[]>([]);

  const gap = (1 - MARGIN * 2) / (size - 1);
  const posOf = (node: number): Pt => [MARGIN + (node % size) * gap, MARGIN + Math.floor(node / size) * gap];
  const nodes = [...new Set(edges.flat())].sort((a, b) => a - b);

  const update = (next: number[]) => {
    pathRef.current = next;
    setPath(next);
  };

  /** pressed: 새로 누른 경우. 아직 선을 긋지 않았다면 출발점을 바꿀 수 있다. */
  const visit = (node: number, pressed: boolean) => {
    const current = pathRef.current;
    if (doneRef.current || current[current.length - 1] === node) return;
    if (current.length > 0 && openMoves(question, current)?.includes(node)) {
      const next = [...current, node];
      update(next);
      if (next.length === edges.length + 1 || openMoves(question, next)?.length === 0) {
        doneRef.current = true;
        onAnswer(next);
      }
    } else if (current.length === 0 || (pressed && current.length === 1)) {
      update([node]);
    }
  };

  const toPoint = (e: { clientX: number; clientY: number }): Pt => {
    const r = areaRef.current!.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
  };
  const nodeAt = (p: Pt): number | undefined =>
    nodes.find((n) => Math.hypot(p[0] - posOf(n)[0], p[1] - posOf(n)[1]) <= gap * REACH);

  /** 빠르게 그어도 점을 건너뛰지 않게 직전 위치와의 사이를 잘게 훑는다. */
  const dragTo = (to: Pt) => {
    const from = lastRef.current!;
    const steps = Math.max(1, Math.ceil(Math.hypot(to[0] - from[0], to[1] - from[1]) / (gap * 0.1)));
    for (let s = 1; s <= steps; s++) {
      const node = nodeAt([from[0] + ((to[0] - from[0]) * s) / steps, from[1] + ((to[1] - from[1]) * s) / steps]);
      if (node !== undefined) visit(node, false);
    }
    lastRef.current = to;
  };

  const stop = (e: PointerEvent) => {
    if (e.isPrimary) lastRef.current = null;
  };

  return (
    <div className="mx-auto flex w-full max-w-[clamp(210px,calc(100svh-17rem),480px)] flex-col gap-3">
      <div
        ref={areaRef}
        data-stroke-area
        className="card relative aspect-square w-full touch-none select-none"
        onPointerDown={(e) => {
          if (!e.isPrimary) return;
          e.currentTarget.setPointerCapture?.(e.pointerId);
          const p = toPoint(e);
          lastRef.current = p;
          const node = nodeAt(p);
          if (node !== undefined) visit(node, true);
        }}
        onPointerMove={(e) => {
          if (!e.isPrimary || !lastRef.current) return;
          const samples = e.nativeEvent.getCoalescedEvents?.() ?? [];
          for (const s of samples.length > 0 ? samples : [e]) dragTo(toPoint(s));
        }}
        onPointerUp={stop}
        onPointerCancel={stop}
      >
        <svg viewBox="0 0 1 1" className="absolute inset-0 size-full" aria-hidden="true">
          {edges.map(([a, b]) => (
            <line
              key={`${a}-${b}`}
              x1={posOf(a)[0]}
              y1={posOf(a)[1]}
              x2={posOf(b)[0]}
              y2={posOf(b)[1]}
              className="stroke-ink-soft"
              strokeWidth={4}
              strokeDasharray="8 7"
              vectorEffect="non-scaling-stroke"
            />
          ))}
          <polyline
            points={path.map((n) => posOf(n).join(',')).join(' ')}
            fill="none"
            className="stroke-accent"
            strokeWidth={12}
            strokeLinecap="round"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        {nodes.map((node) => {
          const [x, y] = posOf(node);
          const here = path[path.length - 1] === node;
          const suggested = path.length === 0 && start === node;
          return (
            <button
              key={node}
              type="button"
              data-hit
              data-node={node}
              data-here={here}
              data-start={suggested}
              aria-label={t('dot', { row: Math.floor(node / size) + 1, col: (node % size) + 1 })}
              className="absolute flex size-[48px] -translate-x-1/2 -translate-y-1/2 items-center justify-center"
              style={{ left: `${x * 100}%`, top: `${y * 100}%` }}
              // 포인터 입력은 판 전체가 받는다. 여기서는 키보드(detail === 0)만 처리한다.
              onClick={(e) => {
                if (e.detail === 0) visit(node, true);
              }}
            >
              <span
                className={`block rounded-full border-4 ${
                  here
                    ? 'size-9 border-ink bg-accent'
                    : suggested
                      ? 'size-9 border-accent bg-done'
                      : path.includes(node)
                        ? 'size-6 border-accent bg-accent'
                        : 'size-6 border-ink-soft bg-surface'
                }`}
              />
            </button>
          );
        })}
      </div>
      <button
        type="button"
        data-hit
        className="btn-alt min-h-12 px-4 py-1 text-lg font-semibold"
        onClick={() => {
          if (!doneRef.current) update([]);
        }}
      >
        {t('restart')}
      </button>
    </div>
  );
}
