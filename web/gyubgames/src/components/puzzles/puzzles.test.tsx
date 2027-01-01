import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render } from '@testing-library/react';
import { checkAnswer } from '@/game/puzzles/registry';
import type { MemoryGridQ, NumberOrderQ, ShapeId, ShapeMatchQ, TraceShapeQ } from '@/game/puzzles/types';
import { MemoryGridView } from './MemoryGridView';
import { NumberOrderView } from './NumberOrderView';
import { PuzzleView } from './PuzzleView';
import { ShapeIcon } from './ShapeIcon';
import { ShapeMatchView } from './ShapeMatchView';
import { TraceShapeView } from './TraceShapeView';

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const rect = (left: number, top: number, w: number, h: number) =>
  ({ left, top, right: left + w, bottom: top + h, width: w, height: h, x: left, y: top, toJSON() {} }) as DOMRect;

const numberQ: NumberOrderQ = {
  kind: 'numberOrder',
  tiles: [
    { value: 3, x: 0.2, y: 0.2 },
    { value: 1, x: 0.8, y: 0.2 },
    { value: 4, x: 0.2, y: 0.8 },
    { value: 2, x: 0.8, y: 0.8 },
  ],
};
const tile = (c: HTMLElement, v: number) => c.querySelector<HTMLElement>(`[data-value="${v}"]`)!;

describe('NumberOrderView', () => {
  it('순서대로 누르면 정답 배열로 한 번 호출', () => {
    const onAnswer = vi.fn();
    const { container } = render(<NumberOrderView question={numberQ} onAnswer={onAnswer} />);
    for (const v of [1, 2, 3, 4]) fireEvent.pointerUp(tile(container, v));
    expect(onAnswer).toHaveBeenCalledTimes(1);
    expect(onAnswer).toHaveBeenCalledWith([1, 2, 3, 4]);
    expect(checkAnswer(numberQ, onAnswer.mock.calls[0][0])).toBe(true);
  });

  it('틀리면 즉시 호출되고 이후 입력은 무시', () => {
    const onAnswer = vi.fn();
    const { container } = render(<NumberOrderView question={numberQ} onAnswer={onAnswer} />);
    fireEvent.pointerUp(tile(container, 1));
    fireEvent.pointerUp(tile(container, 3));
    expect(onAnswer).toHaveBeenCalledTimes(1);
    expect(onAnswer).toHaveBeenCalledWith([1, 3]);
    fireEvent.pointerUp(tile(container, 2));
    expect(onAnswer).toHaveBeenCalledTimes(1);
    expect(checkAnswer(numberQ, [1, 3])).toBe(false);
  });

  it('같은 타일에 pointerup이 두 번 와도 한 번만 기록', () => {
    const onAnswer = vi.fn();
    const { container } = render(<NumberOrderView question={numberQ} onAnswer={onAnswer} />);
    fireEvent.pointerUp(tile(container, 1));
    fireEvent.pointerUp(tile(container, 1));
    fireEvent.click(tile(container, 1), { detail: 1 });
    for (const v of [2, 3, 4]) fireEvent.pointerUp(tile(container, v));
    expect(onAnswer).toHaveBeenCalledWith([1, 2, 3, 4]);
  });

  it('누른 타일은 표시가 바뀐다', () => {
    const { container } = render(<NumberOrderView question={numberQ} onAnswer={() => {}} />);
    expect(tile(container, 1).dataset.pressed).toBe('false');
    const before = tile(container, 1).className;
    fireEvent.pointerUp(tile(container, 1));
    expect(tile(container, 1).className).not.toMatch(/opacity/);
    expect(tile(container, 1).dataset.pressed).toBe('true');
    expect(tile(container, 1).className).not.toBe(before);
    expect(tile(container, 1).className).toMatch(/\btile-done\b/);
    expect(tile(container, 2).className).not.toMatch(/\btile-done\b/);
  });

  it('손가락이 타일 밖으로 미끄러져 놓으면 탭으로 세지 않는다', () => {
    const onAnswer = vi.fn();
    const { container } = render(<NumberOrderView question={numberQ} onAnswer={onAnswer} />);
    const t = tile(container, 3);
    t.getBoundingClientRect = () => rect(100, 100, 56, 56);
    fireEvent.pointerDown(t, { clientX: 120, clientY: 120 });
    fireEvent.pointerUp(t, { clientX: 300, clientY: 300 });
    expect(onAnswer).not.toHaveBeenCalled();
    expect(t.dataset.pressed).toBe('false');
    fireEvent.pointerDown(t, { clientX: 120, clientY: 120 });
    fireEvent.pointerUp(t, { clientX: 130, clientY: 130 });
    expect(t.dataset.pressed).toBe('true');
  });

  it('키보드 활성화(click detail 0)도 동작', () => {
    const onAnswer = vi.fn();
    const { container } = render(<NumberOrderView question={numberQ} onAnswer={onAnswer} />);
    fireEvent.click(tile(container, 3));
    expect(onAnswer).toHaveBeenCalledWith([3]);
  });
});

const memQ: MemoryGridQ = { kind: 'memoryGrid', size: 3, targets: [0, 4], showMs: 2000 };
const cell = (c: HTMLElement, i: number) => c.querySelector<HTMLElement>(`[data-cell="${i}"]`)!;

describe('MemoryGridView', () => {
  it('보여 주는 동안은 입력 무시, 숨긴 뒤 목표 수만큼 고르면 호출', () => {
    vi.useFakeTimers();
    const onAnswer = vi.fn();
    const { container } = render(<MemoryGridView question={memQ} onAnswer={onAnswer} />);
    expect(cell(container, 0).dataset.lit).toBe('true');
    expect(cell(container, 1).dataset.lit).toBe('false');
    fireEvent.pointerUp(cell(container, 0));
    fireEvent.pointerUp(cell(container, 4));
    expect(onAnswer).not.toHaveBeenCalled();

    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(cell(container, 0).dataset.lit).toBe('false');
    fireEvent.pointerUp(cell(container, 4));
    fireEvent.pointerUp(cell(container, 4));
    expect(onAnswer).not.toHaveBeenCalled();
    fireEvent.pointerUp(cell(container, 0));
    expect(onAnswer).toHaveBeenCalledTimes(1);
    expect(onAnswer).toHaveBeenCalledWith([4, 0]);
    expect(checkAnswer(memQ, [4, 0])).toBe(true);
    fireEvent.pointerUp(cell(container, 1));
    expect(onAnswer).toHaveBeenCalledTimes(1);
  });
});

describe('MemoryGridView onPhaseChange', () => {
  it('showMs 후 recall을 한 번 알린다', () => {
    vi.useFakeTimers();
    const onPhaseChange = vi.fn();
    render(<MemoryGridView question={memQ} onAnswer={() => {}} onPhaseChange={onPhaseChange} />);
    act(() => {
      vi.advanceTimersByTime(1999);
    });
    expect(onPhaseChange).not.toHaveBeenCalled();
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(onPhaseChange).toHaveBeenCalledTimes(1);
    expect(onPhaseChange).toHaveBeenCalledWith('recall');
  });
});

describe('MemoryGridView 콜백 교체', () => {
  it('부모가 새 콜백으로 다시 렌더해도 숨김 타이머는 showMs를 지킨다', () => {
    vi.useFakeTimers();
    const first = vi.fn();
    const second = vi.fn();
    const { rerender, container } = render(
      <MemoryGridView question={memQ} onAnswer={() => {}} onPhaseChange={first} />,
    );
    act(() => {
      vi.advanceTimersByTime(1500);
    });
    rerender(<MemoryGridView question={memQ} onAnswer={() => {}} onPhaseChange={second} />);
    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledWith('recall');
    expect(container.querySelector<HTMLElement>('[data-cell="0"]')!.dataset.lit).toBe('false');
  });
});

const matchQ: ShapeMatchQ = {
  kind: 'shapeMatch',
  items: [
    { id: 'item-0', shape: 'circle' },
    { id: 'item-1', shape: 'star' },
  ],
  slots: [
    { id: 'slot-0', shape: 'star' },
    { id: 'slot-1', shape: 'circle' },
  ],
};

function setupMatch(onAnswer: (a: unknown) => void) {
  const r = render(<ShapeMatchView question={matchQ} onAnswer={onAnswer} />);
  const slot0 = r.container.querySelector<HTMLElement>('[data-slot-id="slot-0"]')!;
  const slot1 = r.container.querySelector<HTMLElement>('[data-slot-id="slot-1"]')!;
  slot0.getBoundingClientRect = () => rect(0, 0, 100, 100);
  slot1.getBoundingClientRect = () => rect(200, 0, 100, 100);
  const item = (id: string) => r.container.querySelector<HTMLElement>(`[data-item-id="${id}"]`)!;
  const dragTo = (id: string, x: number, y: number) => {
    const el = item(id);
    fireEvent.pointerDown(el, { clientX: 150, clientY: 300, pointerId: 1, isPrimary: true });
    fireEvent.pointerMove(el, { clientX: x, clientY: y, pointerId: 1, isPrimary: true });
    fireEvent.pointerUp(el, { clientX: x, clientY: y, pointerId: 1, isPrimary: true });
  };
  return { ...r, item, dragTo };
}

describe('ShapeMatchView', () => {
  it('모두 맞게 놓으면 정답 매칭 배열로 호출', () => {
    const onAnswer = vi.fn();
    const { dragTo } = setupMatch(onAnswer);
    dragTo('item-0', 250, 50);
    expect(onAnswer).not.toHaveBeenCalled();
    dragTo('item-1', 50, 50);
    expect(onAnswer).toHaveBeenCalledTimes(1);
    const answer = onAnswer.mock.calls[0][0];
    expect(answer).toEqual([
      { itemId: 'item-0', slotId: 'slot-1' },
      { itemId: 'item-1', slotId: 'slot-0' },
    ]);
    expect(checkAnswer(matchQ, answer)).toBe(true);
  });

  it('다른 모양 slot에 놓으면 즉시 오답 호출, 이후 입력 무시', () => {
    const onAnswer = vi.fn();
    const { dragTo } = setupMatch(onAnswer);
    dragTo('item-0', 50, 50);
    expect(onAnswer).toHaveBeenCalledTimes(1);
    expect(checkAnswer(matchQ, onAnswer.mock.calls[0][0])).toBe(false);
    dragTo('item-1', 50, 50);
    expect(onAnswer).toHaveBeenCalledTimes(1);
  });

  it('보조 포인터(두 번째 손가락)로는 드래그를 시작하거나 끝내지 못한다', () => {
    const onAnswer = vi.fn();
    const { item } = setupMatch(onAnswer);
    const el = item('item-0');
    fireEvent.pointerDown(el, { clientX: 150, clientY: 300, pointerId: 2, isPrimary: false });
    fireEvent.pointerMove(el, { clientX: 250, clientY: 50, pointerId: 2, isPrimary: false });
    fireEvent.pointerUp(el, { clientX: 250, clientY: 50, pointerId: 2, isPrimary: false });
    expect(onAnswer).not.toHaveBeenCalled();
    expect(el.dataset.placed).toBe('false');
    // 주 포인터로 드래그 중 보조 포인터가 놓아도 드롭되지 않는다.
    fireEvent.pointerDown(el, { clientX: 150, clientY: 300, pointerId: 1, isPrimary: true });
    fireEvent.pointerUp(el, { clientX: 250, clientY: 50, pointerId: 2, isPrimary: false });
    expect(el.dataset.placed).toBe('false');
    expect(onAnswer).not.toHaveBeenCalled();
  });

  it('slot 밖에 놓으면 아무 일도 없고 드래그 중 setPointerCapture 사용', () => {
    const onAnswer = vi.fn();
    const { item, dragTo } = setupMatch(onAnswer);
    const capture = vi.fn();
    item('item-0').setPointerCapture = capture;
    dragTo('item-0', 500, 500);
    expect(capture).toHaveBeenCalledWith(1);
    expect(onAnswer).not.toHaveBeenCalled();
    expect(item('item-0').dataset.placed).toBe('false');
  });
});

const traceQ: TraceShapeQ = {
  kind: 'traceShape',
  path: [
    [0.2, 0.2],
    [0.8, 0.2],
    [0.5, 0.8],
  ],
  tolerance: 0.1,
};

describe('TraceShapeView', () => {
  it('pointerup에 정규화 좌표 배열로 한 번 호출하며 정답으로 검증됨', () => {
    const onAnswer = vi.fn();
    const { container } = render(<TraceShapeView question={traceQ} onAnswer={onAnswer} />);
    const area = container.querySelector<HTMLElement>('[data-trace-area]')!;
    area.getBoundingClientRect = () => rect(100, 50, 400, 400);
    const toClient = (p: readonly [number, number]) => ({ clientX: 100 + p[0] * 400, clientY: 50 + p[1] * 400 });

    const poly = [...traceQ.path, traceQ.path[0]];
    const pts: [number, number][] = [];
    for (let i = 0; i < poly.length - 1; i++) {
      for (let s = 0; s < 20; s++) {
        const t = s / 20;
        pts.push([
          poly[i][0] + (poly[i + 1][0] - poly[i][0]) * t,
          poly[i][1] + (poly[i + 1][1] - poly[i][1]) * t,
        ]);
      }
    }
    const last = pts.length - 1;
    fireEvent.pointerDown(area, { ...toClient(pts[0]), pointerId: 1, isPrimary: true });
    pts.slice(1, last).forEach((p) => fireEvent.pointerMove(area, { ...toClient(p), pointerId: 1, isPrimary: true }));
    expect(onAnswer).not.toHaveBeenCalled();
    fireEvent.pointerUp(area, { ...toClient(pts[last]), pointerId: 1, isPrimary: true });
    fireEvent.pointerUp(area, { ...toClient(pts[last]), pointerId: 1, isPrimary: true });

    expect(onAnswer).toHaveBeenCalledTimes(1);
    const answer = onAnswer.mock.calls[0][0] as [number, number][];
    expect(answer).toHaveLength(pts.length);
    expect(answer[0]).toEqual([0.2, 0.2]);
    expect(answer.every(([x, y]) => x === Math.round(x * 1000) / 1000 && y === Math.round(y * 1000) / 1000)).toBe(true);
    expect(checkAnswer(traceQ, answer)).toBe(true);
  });

  it('짧게 한 번 탭하면(점 2개) 제출하지 않고 획을 지운다', () => {
    const onAnswer = vi.fn();
    const { container } = render(<TraceShapeView question={traceQ} onAnswer={onAnswer} />);
    const area = container.querySelector<HTMLElement>('[data-trace-area]')!;
    area.getBoundingClientRect = () => rect(0, 0, 400, 400);
    fireEvent.pointerDown(area, { clientX: 100, clientY: 100, pointerId: 1, isPrimary: true });
    fireEvent.pointerUp(area, { clientX: 100, clientY: 100, pointerId: 1, isPrimary: true });
    expect(onAnswer).not.toHaveBeenCalled();
    expect(container.querySelector('polyline')).toBeNull();
  });

  it('점은 많아도 경로가 너무 짧으면 제출하지 않고, 이어서 다시 그리면 제출된다', () => {
    const onAnswer = vi.fn();
    const { container } = render(<TraceShapeView question={traceQ} onAnswer={onAnswer} />);
    const area = container.querySelector<HTMLElement>('[data-trace-area]')!;
    area.getBoundingClientRect = () => rect(0, 0, 400, 400);
    const ev = (x: number, y: number) => ({ clientX: x, clientY: y, pointerId: 1, isPrimary: true });
    fireEvent.pointerDown(area, ev(100, 100));
    for (let i = 0; i < 40; i++) fireEvent.pointerMove(area, ev(100 + i * 0.1, 100));
    fireEvent.pointerUp(area, ev(104, 100));
    expect(onAnswer).not.toHaveBeenCalled();
    fireEvent.pointerDown(area, ev(40, 40));
    for (let i = 1; i < 60; i++) fireEvent.pointerMove(area, ev(40 + i * 5, 40));
    fireEvent.pointerUp(area, ev(340, 40));
    expect(onAnswer).toHaveBeenCalledTimes(1);
    expect((onAnswer.mock.calls[0][0] as unknown[]).length).toBe(61);
  });

  it('getCoalescedEvents가 있으면 합쳐진 점들을 모두 모은다', () => {
    const onAnswer = vi.fn();
    const { container } = render(<TraceShapeView question={traceQ} onAnswer={onAnswer} />);
    const area = container.querySelector<HTMLElement>('[data-trace-area]')!;
    area.getBoundingClientRect = () => rect(0, 0, 400, 400);
    fireEvent.pointerDown(area, { clientX: 0, clientY: 0, pointerId: 1, isPrimary: true });
    const move = new MouseEvent('pointermove', { bubbles: true, clientX: 400, clientY: 0 });
    Object.assign(move, {
      pointerId: 1,
      isPrimary: true,
      getCoalescedEvents: () =>
        Array.from({ length: 50 }, (_, i) => ({ clientX: (i + 1) * 8, clientY: 0 })),
    });
    act(() => {
      area.dispatchEvent(move);
    });
    fireEvent.pointerUp(area, { clientX: 400, clientY: 0, pointerId: 1, isPrimary: true });
    expect(onAnswer).toHaveBeenCalledTimes(1);
    expect((onAnswer.mock.calls[0][0] as unknown[]).length).toBe(52); // down 1 + coalesced 50 + up 1
  });

  it('보조 포인터(두 번째 손가락)는 무시한다', () => {
    const onAnswer = vi.fn();
    const { container } = render(<TraceShapeView question={traceQ} onAnswer={onAnswer} />);
    const area = container.querySelector<HTMLElement>('[data-trace-area]')!;
    area.getBoundingClientRect = () => rect(0, 0, 400, 400);
    fireEvent.pointerDown(area, { clientX: 0, clientY: 0, pointerId: 2, isPrimary: false });
    for (let i = 1; i < 60; i++) fireEvent.pointerMove(area, { clientX: i * 6, clientY: 0, pointerId: 2, isPrimary: false });
    fireEvent.pointerUp(area, { clientX: 360, clientY: 0, pointerId: 2, isPrimary: false });
    expect(onAnswer).not.toHaveBeenCalled();
  });

  it('pointerdown 없이 움직이면 기록하지 않는다', () => {
    const onAnswer = vi.fn();
    const { container } = render(<TraceShapeView question={traceQ} onAnswer={onAnswer} />);
    const area = container.querySelector<HTMLElement>('[data-trace-area]')!;
    area.getBoundingClientRect = () => rect(0, 0, 100, 100);
    fireEvent.pointerMove(area, { clientX: 10, clientY: 10 });
    fireEvent.pointerUp(area, { clientX: 10, clientY: 10 });
    expect(onAnswer).not.toHaveBeenCalled();
  });
});

describe('공통', () => {
  it('ShapeIcon은 6개 도형 모두 SVG로 그린다', () => {
    const shapes: ShapeId[] = ['circle', 'square', 'triangle', 'star', 'heart', 'diamond'];
    for (const s of shapes) {
      const { container } = render(<ShapeIcon shape={s} />);
      expect(container.querySelector(`svg[data-shape="${s}"] > *`)).not.toBeNull();
      cleanup();
    }
  });

  it('PuzzleView는 kind로 분기한다', () => {
    const q = [numberQ, memQ, matchQ, traceQ];
    const marks = ['[data-value]', '[data-cell]', '[data-slot-id]', '[data-trace-area]'];
    q.forEach((question, i) => {
      const { container } = render(<PuzzleView question={question} onAnswer={() => {}} />);
      expect(container.querySelector(marks[i])).not.toBeNull();
      cleanup();
    });
  });

  it('모든 터치 요소(data-hit)에 48px 이상 크기 클래스가 있다', () => {
    const big = /\b(size-(1[2-9]|[2-9]\d)|min-h-12|min-h-\[48px\]|size-\[clamp\(48px|aspect-square|tile-size)/;
    for (const question of [numberQ, memQ, matchQ, traceQ]) {
      const { container } = render(<PuzzleView question={question} onAnswer={() => {}} />);
      const hits = container.querySelectorAll('[data-hit]');
      expect(hits.length).toBeGreaterThan(0);
      hits.forEach((el) => expect(el.className).toMatch(big));
      cleanup();
    }
  });
});
