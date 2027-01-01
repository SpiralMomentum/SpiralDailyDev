import Link from 'next/link';
import { useTranslations } from 'next-intl';
import { DIFFICULTY_RULES, type DifficultyLevel } from '@/game/difficulty';
import type { GameId } from '@/game/games';

const LEVELS: readonly DifficultyLevel[] = [1, 2, 3, 4, 5];

/** 게임 소개와 난이도 선택. 모든 게임이 같이 쓴다. */
export function GameIntro({ game, locale }: { game: GameId; locale: string }) {
  const t = useTranslations('Game');
  const tGames = useTranslations('Games');
  return (
    <main className="mx-auto w-full max-w-3xl p-6">
      <h1 className="mb-4 text-3xl font-bold text-ink-soft">{tGames(`${game}.introTitle`)}</h1>
      <p className="mb-6 text-xl">{tGames(`${game}.intro`)}</p>
      <h2 className="mb-3 text-2xl font-semibold text-ink-soft">{t('selectLevel')}</h2>
      <ul className="flex flex-col gap-3">
        {LEVELS.map((level) => (
          <li key={level}>
            <Link href={`/${locale}/games/${game}/play?level=${level}`} className="flex min-h-12 flex-col gap-1 card p-4">
              <span className="text-xl font-semibold">{t(`levelName.${level}`)}</span>
              <span>{t('maxMistakes', { count: DIFFICULTY_RULES[level].maxMistakes })}</span>
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
