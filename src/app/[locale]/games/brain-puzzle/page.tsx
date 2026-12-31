import Link from 'next/link';
import { useTranslations } from 'next-intl';
import { setRequestLocale } from 'next-intl/server';
import { use } from 'react';
import { DIFFICULTY_RULES, type DifficultyLevel } from '@/game/difficulty';

const LEVELS: readonly DifficultyLevel[] = [1, 2, 3, 4, 5];

export default function BrainPuzzleIntroPage({ params }: PageProps<'/[locale]/games/brain-puzzle'>) {
  const { locale } = use(params);
  setRequestLocale(locale);
  const tp = useTranslations('Portal');
  const t = useTranslations('Game');

  return (
    <main className="mx-auto w-full max-w-3xl p-6">
      <h1 className="mb-4 text-3xl font-bold">{tp('brainPuzzleTitle')}</h1>
      <p className="mb-6 text-xl">{t('intro')}</p>
      <h2 className="mb-3 text-2xl font-semibold">{t('selectLevel')}</h2>
      <ul className="flex flex-col gap-3">
        {LEVELS.map((level) => {
          const rule = DIFFICULTY_RULES[level];
          return (
            <li key={level}>
              <Link
                href={`/${locale}/games/brain-puzzle/play?level=${level}`}
                className="flex min-h-12 flex-col gap-1 rounded-xl border-2 border-foreground p-4"
              >
                <span className="text-xl font-semibold">{t('level', { level })}</span>
                <span>
                  {t('timeLimit', { seconds: rule.timeLimitMs / 1000 })} · {t('maxMistakes', { count: rule.maxMistakes })}
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </main>
  );
}
