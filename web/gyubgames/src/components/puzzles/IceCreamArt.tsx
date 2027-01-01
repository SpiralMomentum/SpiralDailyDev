import type { FlavorId } from '@/game/puzzles/types';

const LINE = '#3b1d4a';

/** 음식 그림이라 테마와 무관하게 같은 색을 쓴다. 색을 구분하기 어려워도 알 수 있게 맛마다 무늬가 다르다. */
const FLAVORS: Record<FlavorId, { fill: string; marks: React.ReactNode }> = {
  strawberry: {
    fill: '#f472a6',
    marks: [[-17, 2], [-8, -6], [0, 3], [9, -6], [17, 2]].map(([x, y]) => (
      <ellipse key={x} cx={x} cy={y} rx="1.8" ry="3" fill="#fff7c2" />
    )),
  },
  vanilla: { fill: '#fff3c4', marks: null },
  chocolate: {
    fill: '#8b5232',
    marks: <path d="M-22 1 L-13 -7 L-4 3 L5 -7 L14 3 L22 -4" fill="none" stroke="#fff3c4" strokeWidth="3" />,
  },
  mint: {
    fill: '#8be3c5',
    marks: [[-18, -1], [-8, 2], [1, -7], [9, 2], [18, -2]].map(([x, y]) => (
      <rect key={x} x={x - 3} y={y - 2.5} width="6" height="5" fill="#4a2a18" />
    )),
  },
  blueberry: {
    fill: '#8f83ea',
    marks: [[-15, -1], [0, -3], [15, -1]].map(([x, y]) => <circle key={x} cx={x} cy={y} r="5" fill="#3a2c94" />),
  },
  mango: {
    fill: '#ffb02e',
    marks: [-16, -5.5, 5.5, 16].map((x) => (
      <path key={x} d={`M${x} -7 V4`} stroke="#b4460b" strokeWidth="3.5" strokeLinecap="round" />
    )),
  },
};

const SCOOP = 'M-27 5 C-28 -25 28 -25 27 5 C27 13 18 13 16 8 C13 15 4 15 1 8 C-3 15 -11 14 -14 8 C-17 13 -27 13 -27 5 Z';
const STEP = 23;
const TOP = 24;
const CONE = 62;

function Scoop({ flavor, x, y }: { flavor: FlavorId; x: number; y: number }) {
  const { fill, marks } = FLAVORS[flavor];
  return (
    <g transform={`translate(${x} ${y})`} data-scoop={flavor}>
      <path d={SCOOP} fill={fill} stroke={LINE} strokeWidth="2" strokeLinejoin="round" />
      {marks}
    </g>
  );
}

export function ScoopIcon({ flavor, className }: { flavor: FlavorId; className?: string }) {
  return (
    <svg viewBox="-31 -22 62 38" className={className} aria-hidden="true">
      <Scoop flavor={flavor} x={0} y={0} />
    </svg>
  );
}

/** total은 다 쌓았을 때의 층수. 양쪽 콘의 크기가 같도록 빈 콘도 같은 높이로 그린다. */
export function Cone({ scoops, total, className }: { scoops: readonly FlavorId[]; total: number; className?: string }) {
  const height = TOP + total * STEP + CONE;
  const yOf = (layer: number) => height - CONE - layer * STEP - 6;
  return (
    <svg viewBox={`0 0 72 ${height}`} className={className} aria-hidden="true">
      <path d={`M13 ${height - CONE} H59 L36 ${height - 2} Z`} fill="#e9a856" stroke={LINE} strokeWidth="2" strokeLinejoin="round" />
      <path
        d={`M24 ${height - CONE} L42 ${height - 17} M40 ${height - CONE} L48 ${height - 31} M48 ${height - CONE} L30 ${height - 17} M32 ${height - CONE} L24 ${height - 31}`}
        stroke="#a8641f"
        strokeWidth="2"
      />
      {scoops.map((flavor, i) => (
        <Scoop key={i} flavor={flavor} x={36} y={yOf(i)} />
      ))}
      {scoops.length < total && (
        <path
          d={SCOOP}
          transform={`translate(36 ${yOf(scoops.length)})`}
          className="fill-none stroke-ink-soft"
          strokeWidth="2"
          strokeDasharray="5 4"
        />
      )}
    </svg>
  );
}
