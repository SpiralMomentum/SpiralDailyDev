import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import messages from '../../../messages/ko.json';
import { PrivacyContent } from './PrivacyContent';
import { SiteFooter } from './SiteFooter';

let mockPath = '/ko';
vi.mock('next/navigation', () => ({ usePathname: () => mockPath }));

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
    for (const s of ['회원가입이 없어요', '쿠키를 쓰지 않아요', 'Vercel', 'Cloudflare', '2027-01-01', '서버로 보내지 않아요', '광고']) {
      expect(text).toContain(s);
    }
    const mail = screen.getByRole('link', { name: 'contact@gyubgames.com' });
    expect(mail.getAttribute('href')).toBe('mailto:contact@gyubgames.com');
  });
  it('쿠키 문구는 쿠키를 쓰지 않는다고 말하고 NEXT_LOCALE을 언급하지 않는다', () => {
    wrap(<PrivacyContent />);
    expect(document.body.textContent).not.toContain('NEXT_LOCALE');
    expect(document.body.textContent).not.toContain('기억하려고');
  });
  it('세 언어 모두 같은 섹션 수를 가진다(섹션 제목은 h2)', () => {
    wrap(<PrivacyContent />);
    expect(screen.getAllByRole('heading', { level: 2 })).toHaveLength(7);
  });
});

describe('SiteFooter', () => {
  it('플레이 화면에서는 보이지 않는다', () => {
    for (const p of ['/ko/games/brain-puzzle/play', '/en/games/other-game/play']) {
      mockPath = p;
      wrap(<SiteFooter locale="ko" />);
      expect(screen.queryByRole('link', { name: '개인정보 안내' })).toBeNull();
      cleanup();
    }
  });
  it('홈, 소개, 개인정보 페이지에서는 보인다', () => {
    for (const p of ['/ko', '/ko/games/brain-puzzle', '/ko/privacy']) {
      mockPath = p;
      wrap(<SiteFooter locale="ko" />);
      expect(screen.getByRole('link', { name: '개인정보 안내' })).toBeTruthy();
      cleanup();
    }
  });
  it('개인정보 안내 링크가 현재 언어 경로를 가리킨다', () => {
    mockPath = '/ko';
    wrap(<SiteFooter locale="ko" />);
    expect(screen.getByRole('link', { name: '개인정보 안내' }).getAttribute('href')).toBe('/ko/privacy');
  });
});
