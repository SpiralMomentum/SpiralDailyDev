import Link from 'next/link';
import { useTranslations } from 'next-intl';
import { setRequestLocale } from 'next-intl/server';
import { use } from 'react';

export default function PortalPage({ params }: PageProps<'/[locale]'>) {
  const { locale } = use(params);
  setRequestLocale(locale);
  const t = useTranslations('Portal');

  return (
    <main className="mx-auto w-full max-w-3xl p-6">
      <h1 className="mb-6 text-3xl font-bold">{t('title')}</h1>
      <Link
        href={`/${locale}/games/brain-puzzle`}
        className="flex min-h-12 items-center rounded-xl border-2 border-foreground p-4 text-xl font-semibold"
      >
        {t('brainPuzzleTitle')}
      </Link>
    </main>
  );
}
