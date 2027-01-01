import type { DifficultyLevel } from '@/game/difficulty';
import type { Rng } from '@/game/rng';
import type { NumberOrderA, NumberOrderQ, PuzzleDefinition } from './types';

const COUNT: Record<DifficultyLevel, number> = { 1: 4, 2: 6, 3: 9, 4: 12, 5: 16 };
const MIN_DIST = 0.18;
const LOW = 0.1;
const HIGH = 0.9;
const ATTEMPTS_PER_TILE = 60;

type Point = { x: number; y: number };

const round3 = (n: number): number => Math.round(n * 1000) / 1000;

const farEnough = (p: Point, placed: Point[]): boolean =>
  placed.every((q) => Math.hypot(p.x - q.x, p.y - q.y) >= MIN_DIST);

function sampleByRejection(rng: Rng, count: number): Point[] | null {
  const placed: Point[] = [];
  for (let i = 0; i < count; i++) {
    let found: Point | null = null;
    for (let a = 0; a < ATTEMPTS_PER_TILE && !found; a++) {
      const p = {
        x: round3(LOW + rng.next() * (HIGH - LOW)),
        y: round3(LOW + rng.next() * (HIGH - LOW)),
      };
      if (farEnough(p, placed)) found = p;
    }
    if (!found) return null;
    placed.push(found);
  }
  return placed;
}

/** 격자 칸 중심에 칸 안에서만 흔들어 배치한다. 칸 간격이 MIN_DIST보다 충분히 커서 항상 성공한다. */
function gridLayout(rng: Rng, count: number): Point[] {
  const cols = Math.ceil(Math.sqrt(count));
  const rows = Math.ceil(count / cols);
  const cw = (HIGH - LOW) / cols;
  const ch = (HIGH - LOW) / rows;
  // 이웃 칸의 타일끼리 최소 거리를 지키도록 흔들림 폭을 제한한다.
  const jx = Math.max(0, (cw - MIN_DIST) / 2 - 0.005);
  const jy = Math.max(0, (ch - MIN_DIST) / 2 - 0.005);
  return rng.shuffle(Array.from({ length: cols * rows }, (_, i) => i))
    .slice(0, count)
    .map((cell) => ({
      x: round3(LOW + cw * ((cell % cols) + 0.5) + (rng.next() * 2 - 1) * jx),
      y: round3(LOW + ch * (Math.floor(cell / cols) + 0.5) + (rng.next() * 2 - 1) * jy),
    }));
}

export const numberOrder: PuzzleDefinition<NumberOrderQ, NumberOrderA> = {
  kind: 'numberOrder',

  generate(rng, level) {
    const count = COUNT[level];
    const points = sampleByRejection(rng, count) ?? gridLayout(rng, count);
    const values = rng.shuffle(Array.from({ length: count }, (_, i) => i + 1));
    return {
      kind: 'numberOrder',
      tiles: points.map((p, i) => ({ value: values[i], x: p.x, y: p.y })),
    };
  },

  check(question, answer) {
    const n = question.tiles.length;
    return answer.length === n && answer.every((v, i) => v === i + 1);
  },
};
