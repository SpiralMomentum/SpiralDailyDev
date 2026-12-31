'use client';

import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import type { EndReason } from '@/game/run';

interface ResultViewProps {
  score: number;
  reason: EndReason;
  best: number;
  isNewRecord: boolean;
  onRetry(): void;
}

const buttonClass =
  'flex min-h-12 items-center justify-center rounded-xl border-2 border-foreground px-6 py-3 text-xl font-semibold';

export function ResultView({ score, reason, best, isNewRecord, onRetry }: ResultViewProps) {
  const t = useTranslations('Result');
  const locale = useLocale();
  return (
    <section className="mx-auto flex w-full max-w-md flex-col gap-4 text-center">
      <h1 className="text-3xl font-bold">{t('title')}</h1>
      <p className="text-xl">{t(reason === 'time' ? 'reasonTime' : 'reasonMistakes')}</p>
      <p className="text-xl">
        {t('score')}: <strong className="text-4xl" data-testid="result-score">{score}</strong>
      </p>
      <p className="text-xl">
        {t('best')}: <strong data-testid="result-best">{best}</strong>
      </p>
      {isNewRecord && (
        <p className="text-2xl font-bold text-emerald-800 dark:text-emerald-300">{t('newRecord')}</p>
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
