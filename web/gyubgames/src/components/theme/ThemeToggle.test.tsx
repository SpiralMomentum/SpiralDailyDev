import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import ko from '../../../messages/ko.json';
import en from '../../../messages/en.json';
import zh from '../../../messages/zh.json';
import { ThemeToggle } from './ThemeToggle';

beforeEach(() => {
  localStorage.clear();
  document.documentElement.dataset.theme = 'pastel';
});
afterEach(cleanup);

const renderToggle = (locale: string, messages: object) =>
  render(
    <NextIntlClientProvider locale={locale} messages={messages}>
      <ThemeToggle />
    </NextIntlClientProvider>,
  );

describe('ThemeToggle', () => {
  it('누르면 large로 바뀌고 문구가 바뀌고 저장된다', async () => {
    renderToggle('ko', ko);
    fireEvent.click(screen.getByRole('button'));
    expect(document.documentElement.dataset.theme).toBe('large');
    expect(await screen.findByText('기본 화면으로 보기')).toBeTruthy();
    expect(localStorage.getItem('mgp.theme')).toBe('large');
  });

  it('다시 누르면 pastel로 돌아온다', async () => {
    renderToggle('ko', ko);
    fireEvent.click(screen.getByRole('button'));
    fireEvent.click(await screen.findByRole('button'));
    expect(document.documentElement.dataset.theme).toBe('pastel');
    expect(await screen.findByText('가 큰 글씨로 보기')).toBeTruthy();
    expect(localStorage.getItem('mgp.theme')).toBe('pastel');
  });

  it('두 문구를 모두 그리고 CSS(html[data-theme])가 하나만 보이게 한다', () => {
    renderToggle('ko', ko);
    const toLarge = screen.getByText('가 큰 글씨로 보기');
    const toDefault = screen.getByText('기본 화면으로 보기');
    expect(toLarge.className).toContain('toggle-label-to-large');
    expect(toDefault.className).toContain('toggle-label-to-default');
  });

  it('48px 이상 크기 클래스와 en/zh 문구', () => {
    renderToggle('en', en);
    expect(screen.getByRole('button').className).toMatch(/min-h-\[48px\]/);
    cleanup();
    renderToggle('zh', zh);
    expect(screen.getByRole('button').textContent).toBeTruthy();
  });
});
