import { iceCream } from './iceCream';
import { memoryGrid } from './memoryGrid';
import { numberOrder } from './numberOrder';
import { oneStroke } from './oneStroke';
import { shapeMatch } from './shapeMatch';
import { traceShape } from './traceShape';
import type { FlavorId, PuzzleDefinition, PuzzleKind, Question } from './types';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const PUZZLES: Record<PuzzleKind, PuzzleDefinition<any, any>> = {
  numberOrder,
  memoryGrid,
  shapeMatch,
  traceShape,
  iceCream,
  oneStroke,
};

/** 서버가 신뢰하지 않는 클라이언트 입력이 오므로, 점/목록 크기를 제한한다. */
const MAX_ANSWER_LENGTH = 5000;

const isList = (a: unknown): a is unknown[] => Array.isArray(a) && a.length <= MAX_ANSWER_LENGTH;
const isInt = (v: unknown): v is number => typeof v === 'number' && Number.isInteger(v);
const isFiniteNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

/** 답 형태 검사 후 퍼즐별 check를 호출한다. 어떤 입력에도 예외를 던지지 않는다. */
export function checkAnswer(q: Question, answer: unknown): boolean {
  try {
    if (!isList(answer)) return false;
    switch (q.kind) {
      case 'numberOrder':
        return answer.every(isInt) && numberOrder.check(q, answer as number[]);
      case 'memoryGrid':
        return answer.every(isInt) && memoryGrid.check(q, answer as number[]);
      case 'shapeMatch':
        return (
          answer.every(
            (a) =>
              typeof a === 'object' &&
              a !== null &&
              typeof (a as { itemId?: unknown }).itemId === 'string' &&
              typeof (a as { slotId?: unknown }).slotId === 'string',
          ) && shapeMatch.check(q, answer as { itemId: string; slotId: string }[])
        );
      case 'traceShape':
        return (
          answer.every(
            (p) => Array.isArray(p) && p.length === 2 && isFiniteNum(p[0]) && isFiniteNum(p[1]),
          ) && traceShape.check(q, answer as [number, number][])
        );
      case 'iceCream':
        return answer.every((f) => typeof f === 'string') && iceCream.check(q, answer as FlavorId[]);
      case 'oneStroke':
        return answer.every(isInt) && oneStroke.check(q, answer as number[]);
      default:
        return false;
    }
  } catch {
    return false;
  }
}
