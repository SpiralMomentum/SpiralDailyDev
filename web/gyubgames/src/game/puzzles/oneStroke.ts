import type { DifficultyLevel } from '@/game/difficulty';
import type { Rng } from '@/game/rng';
import type { OneStrokeA, OneStrokeQ, PuzzleDefinition } from './types';

/** branch: 갈림길(선이 3개 이상 모인 점)이 있어야 한다. hint: 출발점을 알려 준다. */
const RULES: Record<DifficultyLevel, { size: number; edges: number; branch: boolean; hint: boolean }> = {
  1: { size: 3, edges: 4, branch: false, hint: true },
  2: { size: 3, edges: 6, branch: true, hint: true },
  3: { size: 3, edges: 8, branch: true, hint: false },
  4: { size: 4, edges: 11, branch: true, hint: false },
  5: { size: 4, edges: 14, branch: true, hint: false },
};

const MAX_TRIES = 300;

type Edge = [number, number];

const edgeKey = (a: number, b: number): string => (a < b ? `${a}-${b}` : `${b}-${a}`);

/** 대각선이 점이 아닌 곳에서 엇갈리면 헷갈리므로, 같은 칸의 반대 대각선을 찾는다. 대각선이 아니면 null. */
function crossingKey(a: number, b: number, size: number): string | null {
  const [ar, ac, br, bc] = [Math.floor(a / size), a % size, Math.floor(b / size), b % size];
  return ar !== br && ac !== bc ? edgeKey(ar * size + bc, br * size + ac) : null;
}

function neighbors(node: number, size: number): number[] {
  const row = Math.floor(node / size);
  const col = node % size;
  const out: number[] = [];
  for (let r = Math.max(0, row - 1); r <= Math.min(size - 1, row + 1); r++) {
    for (let c = Math.max(0, col - 1); c <= Math.min(size - 1, col + 1); c++) {
      if (r !== row || c !== col) out.push(r * size + c);
    }
  }
  return out;
}

/** 같은 선을 두 번 지나지 않는 무작위 산책. 산책한 길 자체가 정답이므로 항상 풀 수 있다. */
function walk(rng: Rng, size: number, edges: number): number[] {
  const path = [rng.int(0, size * size - 1)];
  const used = new Set<string>();
  while (path.length <= edges) {
    const here = path[path.length - 1];
    const next = neighbors(here, size).filter((n) => {
      const crossing = crossingKey(here, n, size);
      return !used.has(edgeKey(here, n)) && (crossing === null || !used.has(crossing));
    });
    if (next.length === 0) break;
    const to = rng.pick(next);
    used.add(edgeKey(here, to));
    path.push(to);
  }
  return path;
}

const toEdges = (path: readonly number[]): Edge[] =>
  path
    .slice(1)
    .map((to, i): Edge => [Math.min(path[i], to), Math.max(path[i], to)])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1]); // 정렬해서 그린 순서(정답)를 감춘다.

const hasBranch = (edges: readonly Edge[]): boolean => {
  const nodes = edges.flat();
  return nodes.some((n) => nodes.filter((m) => m === n).length >= 3);
};

/** 현재 점에서 아직 지나지 않은 선으로 갈 수 있는 점들. 선이 아닌 길을 포함한 경로면 null. */
export function openMoves(question: OneStrokeQ, path: readonly number[]): number[] | null {
  const left = new Set(question.edges.map(([a, b]) => edgeKey(a, b)));
  for (let i = 1; i < path.length; i++) {
    if (!left.delete(edgeKey(path[i - 1], path[i]))) return null;
  }
  const here = path[path.length - 1];
  return question.edges
    .filter(([a, b]) => (a === here || b === here) && left.has(edgeKey(a, b)))
    .map(([a, b]) => (a === here ? b : a));
}

export const oneStroke: PuzzleDefinition<OneStrokeQ, OneStrokeA> = {
  kind: 'oneStroke',

  generate(rng, level) {
    const rule = RULES[level];
    let path = walk(rng, rule.size, rule.edges);
    for (let i = 0; i < MAX_TRIES; i++) {
      if (path.length === rule.edges + 1 && (!rule.branch || hasBranch(toEdges(path)))) break;
      path = walk(rng, rule.size, rule.edges);
    }
    return { kind: 'oneStroke', size: rule.size, edges: toEdges(path), start: rule.hint ? path[0] : null };
  },

  check(question, answer) {
    return answer.length === question.edges.length + 1 && openMoves(question, answer) !== null;
  },
};
