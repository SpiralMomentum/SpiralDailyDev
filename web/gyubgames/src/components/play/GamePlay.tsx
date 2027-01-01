import { redirect } from 'next/navigation';
import { Suspense } from 'react';
import { isDifficultyLevel } from '@/game/difficulty';
import type { GameId } from '@/game/games';
import { parseTestSeed } from '@/lib/testSeed';
import { PlayClient } from './PlayClient';

interface GamePlayProps {
  game: GameId;
  locale: string;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

async function PlayContent({ game, locale, searchParams }: GamePlayProps) {
  const { level: raw, seed: rawSeed } = await searchParams;
  const level = typeof raw === 'string' ? Number(raw) : NaN;
  if (!isDifficultyLevel(level) || String(level) !== raw) redirect(`/${locale}/games/${game}`);
  return <PlayClient game={game} level={level} initialSeed={parseTestSeed(rawSeed, process.env.NODE_ENV)} />;
}

/** 주소의 level을 확인하고 판을 연다. 모든 게임이 같이 쓴다. */
export function GamePlay(props: GamePlayProps) {
  return (
    <Suspense fallback={null}>
      <PlayContent {...props} />
    </Suspense>
  );
}
