import type { Metadata } from 'next';
import { getTranslations } from 'next-intl/server';
import type { GameId } from '@/game/games';
import { localeAlternates } from './site';

export async function gameMetadata(locale: string, game: GameId): Promise<Metadata> {
  const t = await getTranslations({ locale, namespace: 'Games' });
  return {
    title: t(`${game}.title`),
    description: t(`${game}.intro`),
    alternates: localeAlternates(locale, `/games/${game}`),
  };
}
