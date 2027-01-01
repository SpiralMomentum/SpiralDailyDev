import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import messages from '../../../messages/ko.json';
import { ResultView } from './ResultView';

afterEach(cleanup);

function renderResult(score: number, previousLast?: number, previousBest?: number) {
  return render(
    <NextIntlClientProvider locale="ko" messages={messages}>
      <ResultView score={score} reason="time" previousLast={previousLast} previousBest={previousBest} onRetry={() => {}} />
    </NextIntlClientProvider>,
  );
}

describe('ResultView 지난번 비교', () => {
  it('직전 10 -> 이번 12', () => {
    renderResult(12, 10);
    expect(screen.getByText('지난번보다 2문제 더 맞혔어요')).toBeTruthy();
  });
  it('직전 12 -> 이번 12', () => {
    renderResult(12, 12);
    expect(screen.getByText('지난번과 같아요')).toBeTruthy();
  });
  it('직전 14 -> 이번 12는 비교 문구가 없다', () => {
    renderResult(12, 14);
    expect(screen.queryByText(/지난번/)).toBeNull();
  });
  it('직전 기록이 없으면 비교 문구가 없다', () => {
    renderResult(12);
    expect(screen.queryByText(/지난번/)).toBeNull();
  });
});

describe('ResultView 최고 기록', () => {
  it('최고 14 -> 이번 12', () => {
    renderResult(12, undefined, 14);
    expect(screen.getByText('최고 기록은 14문제예요')).toBeTruthy();
    expect(screen.queryByText('최고 기록이에요!')).toBeNull();
  });
  it('최고 10 -> 이번 12', () => {
    renderResult(12, undefined, 10);
    expect(screen.getByText('최고 기록이에요!')).toBeTruthy();
  });
  it('첫 판이 0점이면 최고 기록 줄을 숨긴다', () => {
    renderResult(0);
    expect(screen.queryByTestId('result-best')).toBeNull();
    expect(screen.queryByText(/최고 기록/)).toBeNull();
  });
  it('기록이 있는데 0점이면 최고 기록은 그대로 보인다', () => {
    renderResult(0, undefined, 5);
    expect(screen.getByText('최고 기록은 5문제예요')).toBeTruthy();
  });
  it('점수는 N문제로 보인다', () => {
    renderResult(12);
    expect(screen.getByTestId('result-score').textContent).toBe('12문제');
  });
});
