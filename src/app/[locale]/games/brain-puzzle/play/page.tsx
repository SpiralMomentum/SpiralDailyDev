import { redirect } from 'next/navigation';
import { setRequestLocale } from 'next-intl/server';
import { Suspense } from 'react';
import { isDifficultyLevel } from '@/game/difficulty';
import { PlayClient } from '@/components/play/PlayClient';
import { parseTestSeed } from './testSeed';

async function PlayContent({ params, searchParams }: PageProps<'/[locale]/games/brain-puzzle/play'>) {
  const { locale } = await params;
  const { level: raw, seed: rawSeed } = await searchParams;
  const level = typeof raw === 'string' ? Number(raw) : NaN;
  if (!isDifficultyLevel(level) || String(level) !== raw) redirect(`/${locale}/games/brain-puzzle`);
  return <PlayClient level={level} initialSeed={parseTestSeed(rawSeed, process.env.NODE_ENV)} />;
}

export default async function PlayPage(props: PageProps<'/[locale]/games/brain-puzzle/play'>) {
  const { locale } = await props.params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={null}>
      <PlayContent {...props} />
    </Suspense>
  );
}
