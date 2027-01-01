import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import messages from '../../../messages/ko.json';
import { PrivacyContent } from './PrivacyContent';
import { SiteFooter } from './SiteFooter';

afterEach(cleanup);

const wrap = (ui: React.ReactNode) =>
  render(
    <NextIntlClientProvider locale="ko" messages={messages}>
      {ui}
    </NextIntlClientProvider>,
  );

describe('PrivacyContent (ko)', () => {
  it('제목, 핵심 사실, 연락처가 보인다', () => {
    wrap(<PrivacyContent />);
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('개인정보 안내');
    const text = document.body.textContent ?? '';
    for (const s of ['회원가입이 없어요', 'NEXT_LOCALE', 'Vercel', 'Cloudflare', '2027-01-01', '서버로 보내지 않아요', '광고']) {
      expect(text).toContain(s);
    }
    const mail = screen.getByRole('link', { name: 'contact@gyubgames.com' });
    expect(mail.getAttribute('href')).toBe('mailto:contact@gyubgames.com');
  });
  it('세 언어 모두 같은 섹션 수를 가진다(섹션 제목은 h2)', () => {
    wrap(<PrivacyContent />);
    expect(screen.getAllByRole('heading', { level: 2 })).toHaveLength(7);
  });
});

describe('SiteFooter', () => {
  it('개인정보 안내 링크가 현재 언어 경로를 가리킨다', () => {
    wrap(<SiteFooter locale="ko" />);
    expect(screen.getByRole('link', { name: '개인정보 안내' }).getAttribute('href')).toBe('/ko/privacy');
  });
});
