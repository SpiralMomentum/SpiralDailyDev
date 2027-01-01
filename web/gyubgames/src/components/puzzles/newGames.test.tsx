import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import messages from '../../../messages/ko.json';
import type { IceCreamQ, OneStrokeQ, Question } from '@/game/puzzles/types';
import { PuzzleView } from './PuzzleView';

const show = (question: Question) => {
  const onAnswer = vi.fn();
  render(
    <NextIntlClientProvider locale="ko" messages={messages}>
      <PuzzleView question={question} onAnswer={onAnswer} />
    </NextIntlClientProvider>,
  );
  return onAnswer;
};
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('IceCreamView', () => {
  const q: IceCreamQ = { kind: 'iceCream', layers: ['mint', 'mango', 'mint'], choices: ['mint', 'mango', 'vanilla'] };
  const scoops = (id: string) =>
    [...screen.getByTestId(id).querySelectorAll('[data-scoop]')].map((e) => e.getAttribute('data-scoop'));
  const press = (name: string) => fireEvent.pointerUp(screen.getByRole('button', { name }));

  it('왼쪽은 완성품, 오른쪽은 빈 콘에서 시작하고 후보 버튼은 3개다', () => {
    show(q);
    expect(scoops('ice-target')).toEqual(q.layers);
    expect(scoops('ice-mine')).toEqual([]);
    expect(screen.getAllByRole('button')).toHaveLength(3);
  });
  it('순서대로 쌓으면 다 쌓았을 때 한 번만 제출한다', () => {
    const onAnswer = show(q);
    const buttons = () => screen.getAllByRole('button').map((b) => b.getAttribute('data-flavor'));
    press('민트');
    expect(buttons()).toEqual(q.choices);
    press('망고');
    expect(buttons()).toEqual(q.choices);
    expect(scoops('ice-mine')).toEqual(['mint', 'mango']);
    expect(onAnswer).not.toHaveBeenCalled();
    press('민트');
    press('민트');
    expect(onAnswer.mock.calls).toEqual([[['mint', 'mango', 'mint']]]);
  });
  it('틀린 맛을 누르면 바로 제출하고 이후 입력은 무시한다', () => {
    const onAnswer = show(q);
    press('바닐라');
    press('민트');
    expect(onAnswer.mock.calls).toEqual([[['vanilla']]]);
  });
});

describe('OneStrokeView', () => {
  // 0-1-3-0 삼각형에 1-2 꼬리. 정답은 1이나 2에서 시작한다.
  const q: OneStrokeQ = { kind: 'oneStroke', size: 3, edges: [[0, 1], [0, 3], [1, 2], [1, 3]], start: 2 };
  const area = () => document.querySelector<HTMLElement>('[data-stroke-area]')!;
  const at = (n: number) => ({ clientX: 13 + (n % 3) * 37, clientY: 13 + Math.floor(n / 3) * 37, isPrimary: true, pointerId: 1 });
  const down = (n: number) => fireEvent.pointerDown(area(), at(n));
  const move = (n: number) => fireEvent.pointerMove(area(), at(n));
  const up = (n: number) => fireEvent.pointerUp(area(), at(n));
  const here = () => document.querySelector('[data-here="true"]')?.getAttribute('data-node');

  beforeEach(() => {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
      left: 0, top: 0, right: 100, bottom: 100, width: 100, height: 100, x: 0, y: 0, toJSON() {},
    } as DOMRect);
  });

  it('출발점을 표시한다', () => {
    show(q);
    expect(document.querySelector('[data-start="true"]')!.getAttribute('data-node')).toBe('2');
  });
  it('끌어서 모두 지나면 정답을 한 번 제출한다', () => {
    const onAnswer = show(q);
    down(2);
    for (const n of [1, 0, 3, 1, 2]) move(n);
    up(1);
    expect(onAnswer.mock.calls).toEqual([[[2, 1, 0, 3, 1]]]);
  });
  it('점을 차례로 눌러도 된다', () => {
    const onAnswer = show(q);
    for (const n of [2, 1, 3, 0, 1]) { down(n); up(n); }
    expect(onAnswer.mock.calls).toEqual([[[2, 1, 3, 0, 1]]]);
  });
  it('키보드로도 된다', () => {
    const onAnswer = show(q);
    for (const n of [2, 1, 3, 0, 1]) fireEvent.click(document.querySelector(`[data-node="${n}"]`)!, { detail: 0 });
    expect(onAnswer).toHaveBeenCalledWith([2, 1, 3, 0, 1]);
  });
  it('더 갈 선이 없으면 오답으로 제출한다', () => {
    const onAnswer = show(q);
    for (const n of [0, 1, 2]) { down(n); up(n); }
    expect(onAnswer.mock.calls).toEqual([[[0, 1, 2]]]);
  });
  it('지난 선과 없는 선으로는 움직이지 않는다', () => {
    const onAnswer = show(q);
    for (const n of [0, 1, 0]) { down(n); up(n); }
    expect(here()).toBe('1');
    down(3); up(3); down(2); up(2); // 3에서 2로 가는 선은 없다
    expect(here()).toBe('3');
    expect(onAnswer).not.toHaveBeenCalled();
  });
  it('처음부터 다시: 제출 없이 지운다. 출발점만 고른 상태면 다른 점을 눌러 바꾼다', () => {
    const onAnswer = show(q);
    down(0); up(0); down(1); up(1);
    fireEvent.click(screen.getByRole('button', { name: '처음부터 다시' }));
    expect(here()).toBeUndefined();
    down(0); up(0); down(2); up(2);
    expect(here()).toBe('2');
    expect(onAnswer).not.toHaveBeenCalled();
  });
});
