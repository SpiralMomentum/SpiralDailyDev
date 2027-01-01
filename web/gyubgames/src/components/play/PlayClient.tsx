'use client';

import { useEffect, useState } from 'react';
import type { DifficultyLevel } from '@/game/difficulty';
import type { GameId } from '@/game/games';
import { PlayScreen } from './PlayScreen';

function newSeed(): number {
  return crypto.getRandomValues(new Uint32Array(1))[0];
}

/** seed는 클라이언트에서만 만든다(서버 렌더와 하이드레이션 불일치 방지). 계획 2에서 서버 발급으로 교체. */
export function PlayClient({
  game,
  level,
  initialSeed = null,
}: {
  game: GameId;
  level: DifficultyLevel;
  initialSeed?: number | null;
}) {
  const [seed, setSeed] = useState<number | null>(initialSeed);
  useEffect(() => {
    if (initialSeed !== null) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setSeed(newSeed());
  }, [initialSeed]);
  if (seed === null) return null;
  return <PlayScreen key={seed} game={game} level={level} seed={seed} onRetry={() => setSeed(newSeed())} />;
}
