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
    <ul className="mb-2 grid list-none grid-cols-3 gap-1.5 p-0 text-center">
      <li className="card px-1 py-1.5">
        <span className="block text-[max(18px,1.0625rem)] leading-tight">{t('timeLeft')}</span>
        <span className="block text-[max(24px,1.2rem)] font-bold leading-tight text-accent" data-testid="hud-time">
          {t('timeValue', { seconds })}
        </span>
      </li>
      <li className="card px-1 py-1.5">
        <span className="block text-[max(18px,1.0625rem)] font-bold leading-tight" data-testid="hud-lives">
          {t('livesLeft', { count: livesLeft })}
        </span>
      </li>
      <li className="card px-1 py-1.5">
        <span className="block text-[max(18px,1.0625rem)] leading-tight">{t('correctCount')}</span>
        <span className="block text-[max(24px,1.2rem)] font-bold leading-tight text-accent" data-testid="hud-correct">
          {correct}
        </span>
      </li>
    </ul>
  );
}
