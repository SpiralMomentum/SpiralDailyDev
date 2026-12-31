import { useTranslations } from 'next-intl';

interface HudProps {
  remainingMs: number;
  livesLeft: number;
  correct: number;
}

export function Hud({ remainingMs, livesLeft, correct }: HudProps) {
  const t = useTranslations('Game');
  const seconds = Math.max(0, Math.ceil(remainingMs / 1000));
  return (
    <ul className="mb-2 grid list-none grid-cols-3 gap-2 p-0 text-center">
      <li className="card p-2">
        <span className="block text-lg">{t('timeLeft')}</span>
        <span className="block text-2xl font-bold text-accent" data-testid="hud-time">
          {t('timeValue', { seconds })}
        </span>
      </li>
      <li className="card p-2">
        <span className="block text-xl font-bold" data-testid="hud-lives">
          {t('livesLeft', { count: livesLeft })}
        </span>
      </li>
      <li className="card p-2">
        <span className="block text-lg">{t('correctCount')}</span>
        <span className="block text-2xl font-bold text-accent" data-testid="hud-correct">
          {correct}
        </span>
      </li>
    </ul>
  );
}
