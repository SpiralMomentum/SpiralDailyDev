import type { Metadata } from 'next';
import { setRequestLocale } from 'next-intl/server';
import { use } from 'react';
import { GameIntro } from '@/components/play/GameIntro';
import { gameMetadata } from '@/lib/gameMetadata';

export async function generateMetadata({ params }: PageProps<'/[locale]/games/ice-cream-stack'>): Promise<Metadata> {
  return gameMetadata((await params).locale, 'ice-cream-stack');
}

export default function IceCreamStackIntroPage({ params }: PageProps<'/[locale]/games/ice-cream-stack'>) {
  const { locale } = use(params);
  setRequestLocale(locale);
  return <GameIntro game="ice-cream-stack" locale={locale} />;
}
