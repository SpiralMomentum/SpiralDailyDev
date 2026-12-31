'use client';

import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import type { EndReason } from '@/game/run';

interface ResultViewProps {
  score: number;
  reason: EndReason;
  /** 마운트 시점의 같은 난이도 직전 판 점수. */
  previousLast?: number;
  /** 마운트 시점의 같은 난이도 최고 점수. */
  previousBest?: number;
  onRetry(): void;
}

const buttonClass =
  'flex min-h-12 items-center justify-center rounded-xl border-2 border-foreground px-6 py-3 text-xl font-semibold';

export function ResultView({ score, reason, previousLast, previousBest, onRetry }: ResultViewProps) {
  const t = useTranslations('Result');
  const locale = useLocale();
  const isNewBest = score > (previousBest ?? 0);
  const best = Math.max(previousBest ?? 0, score);
  return (
    <section className="mx-auto flex w-full max-w-md flex-col gap-4 text-center">
      <h1 className="text-3xl font-bold">{t(reason === 'time' ? 'title.time' : 'title.mistakes')}</h1>
      <p className="text-4xl font-bold" data-testid="result-score">
        {t('score', { count: score })}
      </p>
      {previousLast !== undefined && score > previousLast && (
        <p className="text-xl">{t('moreThanLast', { diff: score - previousLast })}</p>
      )}
      {previousLast !== undefined && score === previousLast && <p className="text-xl">{t('sameAsLast')}</p>}
      {isNewBest ? (
        <p className="text-2xl font-bold text-emerald-800 dark:text-emerald-300" data-testid="result-best">
          {t('newBest')}
        </p>
      ) : (
        <p className="text-xl" data-testid="result-best">
          {t('bestIs', { best })}
        </p>
      )}
      <button type="button" onClick={onRetry} className={buttonClass}>
        {t('retry')}
      </button>
      <Link href={`/${locale}/games/brain-puzzle`} className={buttonClass}>
        {t('changeLevel')}
      </Link>
    </section>
  );
}
