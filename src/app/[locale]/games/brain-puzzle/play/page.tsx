import { redirect } from 'next/navigation';
import { setRequestLocale } from 'next-intl/server';
import { Suspense } from 'react';
import { isDifficultyLevel } from '@/game/difficulty';
import { PlayClient } from '@/components/play/PlayClient';

async function PlayContent({ params, searchParams }: PageProps<'/[locale]/games/brain-puzzle/play'>) {
  const { locale } = await params;
  const { level: raw } = await searchParams;
  const level = typeof raw === 'string' ? Number(raw) : NaN;
  if (!isDifficultyLevel(level) || String(level) !== raw) redirect(`/${locale}/games/brain-puzzle`);
  return <PlayClient level={level} />;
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
