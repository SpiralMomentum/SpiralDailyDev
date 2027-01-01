import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import ko from '../../../messages/ko.json';
import en from '../../../messages/en.json';
import zh from '../../../messages/zh.json';
import { Hud } from './Hud';
import { ResultView } from './ResultView';

afterEach(cleanup);

const all = { ko, en, zh } as const;

for (const [locale, messages] of Object.entries(all)) {
  describe(`누락된 메시지 가드 (${locale})`, () => {
    const onError = (e: Error) => {
      throw e;
    };
    it('Hud는 누락된 키 없이 렌더된다', () => {
      render(
        <NextIntlClientProvider locale={locale} messages={messages} onError={onError}>
          <Hud remainingMs={30_000} livesLeft={2} correct={1} />
        </NextIntlClientProvider>,
      );
      expect(screen.getByTestId('hud-lives').textContent).not.toMatch(/Game\./);
    });
    it('ResultView는 누락된 키 없이 렌더된다', () => {
      render(
        <NextIntlClientProvider locale={locale} messages={messages} onError={onError}>
          <ResultView score={3} reason="mistakes" previousLast={1} previousBest={2} onRetry={() => {}} />
        </NextIntlClientProvider>,
      );
      expect(document.body.textContent).not.toMatch(/(Game|Result)\./);
    });
  });
}
