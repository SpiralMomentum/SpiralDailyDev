import type { DifficultyLevel } from '@/game/difficulty';
import type { PuzzleDefinition, TraceShapeA, TraceShapeQ } from './types';

const RULES: Record<DifficultyLevel, { vertices: number; tolerance: number }> = {
  1: { vertices: 3, tolerance: 0.12 },
  2: { vertices: 4, tolerance: 0.08 },
  3: { vertices: 6, tolerance: 0.06 },
  4: { vertices: 7, tolerance: 0.05 },
  5: { vertices: 8, tolerance: 0.045 },
};

const MIN_POINTS = 30;
const COVERAGE = 0.9;
const SAMPLE_STEP = 0.02;

type Pt = readonly [number, number];

const round3 = (n: number): number => Math.round(n * 1000) / 1000;

function distToSegment(p: Pt, a: Pt, b: Pt): number {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy;
  const t = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2));
  return Math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy));
}

/** 닫힌 다각형(마지막 -> 처음 변 포함)까지의 최단 거리. */
function distToPolygon(p: Pt, path: readonly Pt[]): number {
  let best = Infinity;
  for (let i = 0; i < path.length; i++) {
    best = Math.min(best, distToSegment(p, path[i], path[(i + 1) % path.length]));
  }
  return best;
}

/** 닫힌 다각형 위를 SAMPLE_STEP 간격으로 샘플링한다. 모든 꼭짓점을 포함한다. */
function samplePolygon(path: readonly Pt[]): Pt[] {
  const out: Pt[] = [];
  for (let i = 0; i < path.length; i++) {
    const a = path[i];
    const b = path[(i + 1) % path.length];
    const steps = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / SAMPLE_STEP));
    for (let s = 0; s < steps; s++) {
      const t = s / steps;
      out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
    }
  }
  return out;
}

export const traceShape: PuzzleDefinition<TraceShapeQ, TraceShapeA> = {
  kind: 'traceShape',

  generate(rng, level) {
    const { vertices, tolerance } = RULES[level];
    const rotation = rng.next() * Math.PI * 2;
    const radius = (0.5 + rng.next() * 0.3) / 2; // 지름 0.5~0.8
    const path = Array.from({ length: vertices }, (_, i): [number, number] => {
      const angle = rotation + (i / vertices) * Math.PI * 2;
      return [round3(0.5 + radius * Math.cos(angle)), round3(0.5 + radius * Math.sin(angle))];
    });
    return { kind: 'traceShape', path, tolerance };
  },

  check(question, answer) {
    const { path, tolerance } = question;
    if (answer.length < MIN_POINTS) return false;

    const samples = samplePolygon(path);
    const covered = samples.filter((s) =>
      answer.some((p) => Math.hypot(p[0] - s[0], p[1] - s[1]) <= tolerance),
    ).length;
    if (covered / samples.length < COVERAGE) return false;

    const mean = answer.reduce((sum, p) => sum + distToPolygon(p, path), 0) / answer.length;
    return mean <= tolerance;
  },
};
