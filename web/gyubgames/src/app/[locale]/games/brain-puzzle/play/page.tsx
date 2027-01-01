import { setRequestLocale } from 'next-intl/server';
import { GamePlay } from '@/components/play/GamePlay';

export default async function BrainPuzzlePlayPage({ params, searchParams }: PageProps<'/[locale]/games/brain-puzzle/play'>) {
  const { locale } = await params;
  setRequestLocale(locale);
  return <GamePlay game="brain-puzzle" locale={locale} searchParams={searchParams} />;
}
