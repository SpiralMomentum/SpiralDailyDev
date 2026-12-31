import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import messages from '../../../messages/ko.json';
import { DIFFICULTY_RULES, type DifficultyLevel } from '@/game/difficulty';
import { generateQuestion } from '@/game/run';
import type { PuzzleKind } from '@/game/puzzles/types';
import { STORE_KEY } from '@/lib/localStore';
import { PlayScreen } from './PlayScreen';

let t = 0;
const now = () => t;

/** 처음 count개 문제가 모두 numberOrder인 seed. UI로 정답/오답을 낼 수 있다. */
function seedWithNumberOrder(level: DifficultyLevel, count: number): number {
  for (let s = 1; s < 5000; s++) {
    if (Array.from({ length: count }, (_, i) => generateQuestion(s, level, i)).every((q) => q.kind === 'numberOrder')) return s;
  }
  throw new Error('seed not found');
}

function renderScreen(level: DifficultyLevel, seed: number, onRetry?: () => void) {
  return render(
    <NextIntlClientProvider locale="ko" messages={messages}>
      <PlayScreen level={level} seed={seed} now={now} onRetry={onRetry} />
    </NextIntlClientProvider>,
  );
}

const tile = (v: number) => document.querySelector<HTMLElement>(`[data-value="${v}"]`)!;
const pressInOrder = (n: number) => {
  for (let v = 1; v <= n; v++) fireEvent.pointerUp(tile(v));
};
const advance = (ms: number) => {
  t += ms;
  act(() => {
    vi.advanceTimersByTime(ms);
  });
};
const solveCurrent = (level: DifficultyLevel, seed: number, index: number) => {
  const q = generateQuestion(seed, level, index);
  if (q.kind !== 'numberOrder') throw new Error('not numberOrder');
  pressInOrder(q.tiles.length);
};

beforeEach(() => {
  t = 0;
  localStorage.clear();
  vi.useFakeTimers();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function seedWithFirstKind(level: DifficultyLevel, kind: PuzzleKind): number {
  for (let s = 1; s < 5000; s++) if (generateQuestion(s, level, 0).kind === kind) return s;
  throw new Error('seed not found');
}

describe('PlayScreen 안내 문구', () => {
  const howTo = messages.Game.howTo;
  const cases: [PuzzleKind, string][] = [
    ['numberOrder', howTo.numberOrder],
    ['shapeMatch', howTo.shapeMatch],
    ['traceShape', howTo.traceShape],
    ['memoryGrid', howTo.memoryGridShow],
  ];
  for (const [kind, text] of cases) {
    it(`${kind} 문제에는 해당 안내가 보인다`, () => {
      renderScreen(5, seedWithFirstKind(5, kind));
      const el = screen.getByText(text);
      expect(el.className).toMatch(/text-(lg|xl|2xl)/);
      for (const other of cases.filter(([k]) => k !== kind)) expect(screen.queryByText(other[1])).toBeNull();
    });
  }

  it('memoryGrid 안내는 목표 칸이 사라지면 바뀐다', () => {
    const seed = seedWithFirstKind(5, 'memoryGrid');
    const q = generateQuestion(seed, 5, 0);
    if (q.kind !== 'memoryGrid') throw new Error('kind');
    renderScreen(5, seed);
    expect(screen.getByText(howTo.memoryGridShow)).toBeTruthy();
    advance(q.showMs);
    expect(screen.queryByText(howTo.memoryGridShow)).toBeNull();
    expect(screen.getByText(howTo.memoryGridRecall)).toBeTruthy();
  });
});

describe('PlayScreen', () => {
  it('정답을 내면 맞힌 수가 오르고, 0.4초 동안 다음 퍼즐을 마운트하지 않는다', () => {
    const seed = seedWithNumberOrder(1, 2);
    renderScreen(1, seed);
    expect(screen.getByTestId('hud-correct').textContent).toBe('0');
    advance(1000);
    solveCurrent(1, seed, 0);
    expect(screen.getByTestId('hud-correct').textContent).toBe('1');
    expect(screen.getByRole('status').textContent).toBe('잘하셨어요!');
    expect(document.querySelector('[data-value]')).toBeNull();
    advance(399);
    expect(document.querySelector('[data-value]')).toBeNull();
    advance(1);
    expect(screen.queryByRole('status')).toBeNull();
    expect(document.querySelector('[data-value]')).not.toBeNull();
  });

  it('오답은 기회를 줄이고 오답 피드백을 보인다', () => {
    const seed = seedWithNumberOrder(1, 1);
    renderScreen(1, seed);
    fireEvent.pointerUp(tile(2));
    expect(screen.getByRole('status').textContent).toBe('괜찮아요, 다음 문제로 가요');
    expect(screen.getByTestId('hud-correct').textContent).toBe('0');
    expect(screen.getByTestId('hud-lives').textContent).toBe(`기회 ${DIFFICULTY_RULES[1].maxMistakes - 1}번 남음`);
  });

  it('제한 시간이 지나면 결과 화면과 끝난 이유(time)', () => {
    renderScreen(5, seedWithNumberOrder(5, 1));
    const clear = vi.spyOn(globalThis, 'clearInterval');
    const removed = vi.spyOn(document, 'removeEventListener');
    advance(59_750);
    expect(screen.queryByText('수고하셨어요!')).toBeNull();
    expect(clear).not.toHaveBeenCalled();
    advance(251);
    expect(screen.getByText('수고하셨어요!')).toBeTruthy();
    expect(clear).toHaveBeenCalledTimes(1);
    expect(removed).toHaveBeenCalledWith('visibilitychange', expect.any(Function));
  });

  it('실수 허용 횟수를 다 쓰면 끝난 이유(mistakes)', () => {
    const seed = seedWithNumberOrder(5, 1);
    renderScreen(5, seed);
    const clear = vi.spyOn(globalThis, 'clearInterval');
    fireEvent.pointerUp(tile(2));
    expect(screen.getByText('수고하셨어요! 기회를 다 쓰셨어요')).toBeTruthy();
    expect(clear).toHaveBeenCalled();
  });

  it('결과에서 최고 기록이 저장되고 신기록이 표시된다', () => {
    const seed = seedWithNumberOrder(5, 1);
    renderScreen(5, seed);
    advance(500);
    solveCurrent(5, seed, 0);
    advance(60_000);
    expect(screen.getByTestId('result-score').textContent).toBe('1문제');
    expect(screen.getByText('최고 기록이에요!')).toBeTruthy();
    const saved = JSON.parse(localStorage.getItem(STORE_KEY)!);
    expect(saved.bestByLevel[5]).toBe(1);
    expect(saved.lastByLevel[5]).toBe(1);
  });

  it('기존 기록 이하이면 신기록이 아니고 최고 기록을 유지한다', () => {
    localStorage.setItem(
      STORE_KEY,
      JSON.stringify({ version: 2, anonId: 'a', bestByLevel: { 5: 3 }, lastByLevel: { 5: 3 }, nickname: null }),
    );
    renderScreen(5, seedWithNumberOrder(5, 1));
    advance(60_000);
    expect(screen.queryByText('최고 기록이에요!')).toBeNull();
    expect(screen.getByTestId('result-best').textContent).toBe('최고 기록은 3문제예요');
    const saved = JSON.parse(localStorage.getItem(STORE_KEY)!);
    expect(saved.bestByLevel[5]).toBe(3);
    expect(saved.lastByLevel[5]).toBe(0);
  });

  it('visibilitychange 후 시간이 지났으면 바로 결과 화면', () => {
    renderScreen(5, seedWithNumberOrder(5, 1));
    t = 61_000; // 탭이 숨겨진 동안 타이머는 멈춰 있었다.
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
    expect(screen.getByText('수고하셨어요!')).toBeTruthy();
  });

  it('다시 하기와 난이도 바꾸기가 제공된다', () => {
    const onRetry = vi.fn();
    renderScreen(5, seedWithNumberOrder(5, 1), onRetry);
    advance(60_000);
    fireEvent.click(screen.getByRole('button', { name: '한 번 더 하기' }));
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('link', { name: '다른 난이도 고르기' }).getAttribute('href')).toBe('/ko/games/brain-puzzle');
  });

  it('언마운트하면 타이머가 모두 정리된다', () => {
    const { unmount } = renderScreen(5, seedWithNumberOrder(5, 1));
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});
