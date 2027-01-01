import type { Metadata } from 'next';
import Link from 'next/link';
import { useTranslations } from 'next-intl';
import { setRequestLocale } from 'next-intl/server';
import { use } from 'react';
import { GAME_IDS } from '@/game/games';
import { localeAlternates } from '@/lib/site';

export async function generateMetadata({ params }: PageProps<'/[locale]'>): Promise<Metadata> {
  const { locale } = await params;
  return { alternates: localeAlternates(locale, '') };
}

export default function PortalPage({ params }: PageProps<'/[locale]'>) {
  const { locale } = use(params);
  setRequestLocale(locale);
  const t = useTranslations('Portal');
  const tGames = useTranslations('Games');

  return (
    <main className="mx-auto w-full max-w-3xl p-6">
      <h1 className="mb-6 text-3xl font-bold text-ink-soft">{t('title')}</h1>
      <ul className="flex flex-col gap-4">
        {GAME_IDS.map((game) => (
          <li key={game}>
            <Link
              href={`/${locale}/games/${game}`}
              className="flex min-h-12 items-center card p-4 text-xl font-semibold"
            >
              {tGames(`${game}.title`)}
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
