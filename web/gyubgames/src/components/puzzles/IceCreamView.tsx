'use client';

import { useState } from 'react';
import { useTranslations } from 'next-intl';
import type { FlavorId, IceCreamQ } from '@/game/puzzles/types';
import { Cone, ScoopIcon } from './IceCreamArt';
import type { PuzzleViewProps } from './NumberOrderView';
import { tapProps } from './tap';

const panelClass = 'card flex min-w-0 flex-col items-center px-1 py-1.5';
const coneClass = 'h-[clamp(130px,calc(100svh-19.5rem),380px)] w-full';

/** 왼쪽 보기와 똑같이 아래부터 쌓는다. 틀린 맛을 고르면 바로 오답으로 끝난다. */
export function IceCreamView({ question, onAnswer }: PuzzleViewProps<IceCreamQ>) {
  const t = useTranslations('IceCream');
  const [stack, setStack] = useState<FlavorId[]>([]);
  const { layers, choices } = question;
  const finished = stack.length === layers.length || stack.some((f, i) => f !== layers[i]);

  const pick = (flavor: FlavorId) => {
    if (finished) return;
    const next = [...stack, flavor];
    setStack(next);
    if (flavor !== layers[stack.length] || next.length === layers.length) onAnswer(next);
  };

  return (
    <div className="mx-auto w-full max-w-[480px]">
      <div className="mb-3 grid grid-cols-2 gap-2">
        <div className={panelClass} data-testid="ice-target">
          <span className="text-lg font-bold leading-tight">{t('target')}</span>
          <Cone scoops={layers} total={layers.length} className={coneClass} />
        </div>
        <div className={panelClass} data-testid="ice-mine">
          <span className="text-lg font-bold leading-tight">{t('mine')}</span>
          <Cone scoops={stack} total={layers.length} className={coneClass} />
        </div>
      </div>
      <div className="grid grid-cols-3 gap-2">
        {choices.map((flavor) => (
          <button
            key={flavor}
            type="button"
            data-hit
            data-flavor={flavor}
            aria-label={t(`flavor.${flavor}`)}
            className="card flex min-h-[60px] touch-none select-none items-center justify-center p-1"
            {...tapProps(() => pick(flavor))}
          >
            <ScoopIcon flavor={flavor} className="h-[46px] w-full" />
          </button>
        ))}
      </div>
    </div>
  );
}
