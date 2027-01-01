import Link from 'next/link';
import { useTranslations } from 'next-intl';

export function SiteFooter({ locale }: { locale: string }) {
  const t = useTranslations('Footer');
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
