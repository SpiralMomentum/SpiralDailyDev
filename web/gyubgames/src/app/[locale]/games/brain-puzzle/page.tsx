import type { Metadata } from 'next';
import { setRequestLocale } from 'next-intl/server';
import { use } from 'react';
import { GameIntro } from '@/components/play/GameIntro';
import { gameMetadata } from '@/lib/gameMetadata';

export async function generateMetadata({ params }: PageProps<'/[locale]/games/brain-puzzle'>): Promise<Metadata> {
  return gameMetadata((await params).locale, 'brain-puzzle');
}

export default function BrainPuzzleIntroPage({ params }: PageProps<'/[locale]/games/brain-puzzle'>) {
  const { locale } = use(params);
  setRequestLocale(locale);
  return <GameIntro game="brain-puzzle" locale={locale} />;
}
