import { useTranslations } from 'next-intl';

interface HudProps {
  remainingMs: number;
  livesLeft: number;
  maxLives: number;
  correct: number;
}

export function Hud({ remainingMs, livesLeft, maxLives, correct }: HudProps) {
  const t = useTranslations('Game');
  const seconds = Math.max(0, Math.ceil(remainingMs / 1000));
  return (
    <dl className="mb-4 grid grid-cols-3 gap-2 text-center">
      <div className="rounded-xl border-2 border-foreground p-2">
        <dt className="text-lg">{t('timeLeft')}</dt>
        <dd className="text-2xl font-bold" data-testid="hud-time">
          {t('timeValue', { seconds })}
        </dd>
      </div>
      <div className="rounded-xl border-2 border-foreground p-2">
        <dt className="text-lg">{t('lives')}</dt>
        <dd className="text-2xl font-bold" data-testid="hud-lives">
          <span aria-hidden className="mr-1 text-red-700 dark:text-red-400">
            {'♥'.repeat(Math.max(0, Math.min(livesLeft, maxLives)))}
          </span>
          {livesLeft}
        </dd>
      </div>
      <div className="rounded-xl border-2 border-foreground p-2">
        <dt className="text-lg">{t('correctCount')}</dt>
        <dd className="text-2xl font-bold" data-testid="hud-correct">
          {correct}
        </dd>
      </div>
    </dl>
  );
}
