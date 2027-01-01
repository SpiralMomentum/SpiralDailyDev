'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useTranslations } from 'next-intl';

/** 플레이 화면(/[locale]/games/<게임>/play)에서는 실수로 판을 떠나지 않게 푸터를 숨긴다. */
export function isPlayPath(pathname: string): boolean {
  return /^\/[^/]+\/games\/[^/]+\/play\/?$/.test(pathname);
}

export function SiteFooter({ locale }: { locale: string }) {
  const t = useTranslations('Footer');
  const pathname = usePathname();
  if (isPlayPath(pathname)) return null;
  return (
    <footer className="mt-auto flex justify-center px-3 py-2">
      <Link
        href={`/${locale}/privacy`}
        className="inline-flex min-h-12 items-center px-2 text-lg text-ink-soft underline"
      >
        {t('privacyLink')}
      </Link>
    </footer>
  );
}
