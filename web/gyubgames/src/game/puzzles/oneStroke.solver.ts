import { openMoves } from './oneStroke';
import type { OneStrokeQ } from './types';

/** 테스트용 풀이기. 정답이 없으면 던진다. */
export function solveOneStroke(q: OneStrokeQ): number[] {
  const search = (path: number[]): number[] | null => {
    if (path.length === q.edges.length + 1) return path;
    for (const n of openMoves(q, path)!) {
      const found = search([...path, n]);
      if (found) return found;
    }
    return null;
  };
  for (const s of q.start !== null ? [q.start] : new Set(q.edges.flat())) {
    const found = search([s]);
    if (found) return found;
  }
  throw new Error('no solution');
}
