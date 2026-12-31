'use client';

import type { ShapeId } from '@/game/puzzles/types';

const SHAPES: Record<ShapeId, React.ReactNode> = {
  circle: <circle cx="50" cy="50" r="38" />,
  square: <rect x="14" y="14" width="72" height="72" rx="6" />,
  triangle: <polygon points="50,10 92,86 8,86" />,
  star: <polygon points="50,6 62,38 96,38 68,58 79,92 50,72 21,92 32,58 4,38 38,38" />,
  heart: <path d="M50 88 C10 58 6 32 24 20 C38 11 50 22 50 30 C50 22 62 11 76 20 C94 32 90 58 50 88 Z" />,
  diamond: <polygon points="50,6 92,50 50,94 8,50" />,
};

interface ShapeIconProps {
  shape: ShapeId;
  /** true면 속을 비우고 점선 윤곽만 그린다(놓을 자리 표시). */
  outline?: boolean;
  className?: string;
}

export function ShapeIcon({ shape, outline = false, className }: ShapeIconProps) {
  return (
    <svg
      viewBox="0 0 100 100"
      className={className}
      data-shape={shape}
      aria-hidden="true"
      fill={outline ? 'none' : '#1d4ed8'}
      stroke={outline ? '#334155' : '#0f172a'}
      strokeWidth={outline ? 4 : 3}
      strokeDasharray={outline ? '8 6' : undefined}
      strokeLinejoin="round"
    >
      {SHAPES[shape]}
    </svg>
  );
}
