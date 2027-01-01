'use client';

import { useSyncExternalStore } from 'react';
import { useTranslations } from 'next-intl';
import { applyTheme, DEFAULT_THEME, writeTheme, type ThemeId } from '@/lib/theme';

const subscribe = (notify: () => void) => {
  const observer = new MutationObserver(notify);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  return () => observer.disconnect();
};

const getSnapshot = (): ThemeId =>
  document.documentElement.dataset.theme === 'large' ? 'large' : 'pastel';

export function ThemeToggle() {
  const t = useTranslations('Theme');
  const theme = useSyncExternalStore(subscribe, getSnapshot, () => DEFAULT_THEME);
  const next: ThemeId = theme === 'large' ? 'pastel' : 'large';

  return (
    <button
      type="button"
      className="theme-toggle inline-flex min-h-[48px] min-w-[48px] items-center justify-center px-4 py-1 text-lg font-bold"
      onClick={() => {
        applyTheme(next);
        try {
          writeTheme(window.localStorage, next);
        } catch {
          // localStorage 접근 자체가 막힌 경우
        }
      }}
    >
      <span className="toggle-label-to-large">{t('toLarge')}</span>
      <span className="toggle-label-to-default">{t('toDefault')}</span>
    </button>
  );
}
