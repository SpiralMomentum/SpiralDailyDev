'use client';

import { useRef, useState } from 'react';
import type { ShapeMatchA, ShapeMatchQ } from '@/game/puzzles/types';
import type { PuzzleViewProps } from './NumberOrderView';
import { ShapeIcon } from './ShapeIcon';

interface Drag {
  itemId: string;
  startX: number;
  startY: number;
  dx: number;
  dy: number;
}

export function ShapeMatchView({ question, onAnswer }: PuzzleViewProps<ShapeMatchQ>) {
  const [matches, setMatches] = useState<ShapeMatchA>([]);
  const [drag, setDrag] = useState<Drag | null>(null);
  const matchesRef = useRef<ShapeMatchA>([]);
  const doneRef = useRef(false);
  const rootRef = useRef<HTMLDivElement>(null);

  const slotAt = (x: number, y: number): string | null => {
    const els = rootRef.current?.querySelectorAll<HTMLElement>('[data-slot-id]') ?? [];
    for (const el of Array.from(els)) {
      const r = el.getBoundingClientRect();
      if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) return el.dataset.slotId ?? null;
    }
    return null;
  };

  const drop = (itemId: string, x: number, y: number) => {
    const slotId = slotAt(x, y);
    if (!slotId || matchesRef.current.some((m) => m.slotId === slotId)) return;
    const item = question.items.find((i) => i.id === itemId);
    const slot = question.slots.find((s) => s.id === slotId);
    if (!item || !slot) return;
    const next = [...matchesRef.current, { itemId, slotId }];
    if (item.shape !== slot.shape) {
      doneRef.current = true;
      onAnswer(next);
      return;
    }
    matchesRef.current = next;
    setMatches(next);
    if (next.length === question.items.length) {
      doneRef.current = true;
      onAnswer(next);
    }
  };

  return (
    <div ref={rootRef} className="mx-auto flex w-full max-w-[480px] flex-col gap-4 sm:gap-8">
      <div className="flex flex-wrap justify-center gap-2 sm:gap-4">
        {question.slots.map((s) => {
          const filled = matches.find((m) => m.slotId === s.id);
          return (
            <div
              key={s.id}
              data-hit
              data-slot-id={s.id}
              data-filled={Boolean(filled)}
              className={`flex size-16 items-center justify-center rounded-2xl border-4 sm:size-24 ${
                filled ? 'border-emerald-700 bg-emerald-100' : 'border-dashed border-slate-700 bg-white'
              }`}
            >
              <ShapeIcon shape={s.shape} outline={!filled} className="size-10 sm:size-16" />
            </div>
          );
        })}
      </div>
      <div className="flex flex-wrap justify-center gap-2 sm:gap-4">
        {question.items.map((it) => {
          const placed = matches.some((m) => m.itemId === it.id);
          const dragging = drag?.itemId === it.id ? drag : null;
          return (
            <div
              key={it.id}
              data-hit
              data-item-id={it.id}
              data-placed={placed}
              style={
                dragging
                  ? { transform: `translate(${dragging.dx}px, ${dragging.dy}px)`, zIndex: 10 }
                  : undefined
              }
              className={`flex size-16 touch-none items-center justify-center rounded-2xl border-4 select-none sm:size-24 ${
                placed ? 'pointer-events-none border-emerald-700 bg-emerald-100 ring-4 ring-emerald-400' : 'cursor-grab border-slate-900 bg-white'
              } ${dragging ? 'shadow-xl ring-4 ring-blue-300' : ''}`}
              onPointerDown={(e) => {
                if (doneRef.current || placed || !e.isPrimary) return;
                e.currentTarget.setPointerCapture?.(e.pointerId);
                setDrag({ itemId: it.id, startX: e.clientX, startY: e.clientY, dx: 0, dy: 0 });
              }}
              onPointerMove={(e) => {
                if (!e.isPrimary) return;
                setDrag((d) =>
                  d && d.itemId === it.id
                    ? { ...d, dx: e.clientX - d.startX, dy: e.clientY - d.startY }
                    : d,
                );
              }}
              onPointerUp={(e) => {
                if (!drag || drag.itemId !== it.id || !e.isPrimary) return;
                setDrag(null);
                if (!doneRef.current) drop(it.id, e.clientX, e.clientY);
              }}
              onPointerCancel={() => setDrag(null)}
            >
              <ShapeIcon shape={it.shape} className="size-10 sm:size-16" />
            </div>
          );
        })}
      </div>
    </div>
  );
}
