import type { Metadata } from 'next';
import { setRequestLocale } from 'next-intl/server';
import { use } from 'react';
import { GameIntro } from '@/components/play/GameIntro';
import { gameMetadata } from '@/lib/gameMetadata';

export async function generateMetadata({ params }: PageProps<'/[locale]/games/one-stroke'>): Promise<Metadata> {
  return gameMetadata((await params).locale, 'one-stroke');
}

export default function OneStrokeIntroPage({ params }: PageProps<'/[locale]/games/one-stroke'>) {
  const { locale } = use(params);
  setRequestLocale(locale);
  return <GameIntro game="one-stroke" locale={locale} />;
}
