'use client';

import type { Question } from '@/game/puzzles/types';
import { IceCreamView } from './IceCreamView';
import { MemoryGridView, type MemoryPhase } from './MemoryGridView';
import { NumberOrderView, type PuzzleViewProps } from './NumberOrderView';
import { OneStrokeView } from './OneStrokeView';
import { ShapeMatchView } from './ShapeMatchView';
import { TraceShapeView } from './TraceShapeView';

export type { PuzzleViewProps, MemoryPhase };

/** kind로 분기한다. 부모는 문제마다 key를 바꿔 새로 마운트해야 한다. */
export function PuzzleView({
  question,
  onAnswer,
  onPhaseChange,
}: PuzzleViewProps<Question> & { onPhaseChange?: (phase: MemoryPhase) => void }) {
  switch (question.kind) {
    case 'numberOrder':
      return <NumberOrderView question={question} onAnswer={onAnswer} />;
    case 'memoryGrid':
      return <MemoryGridView question={question} onAnswer={onAnswer} onPhaseChange={onPhaseChange} />;
    case 'shapeMatch':
      return <ShapeMatchView question={question} onAnswer={onAnswer} />;
    case 'traceShape':
      return <TraceShapeView question={question} onAnswer={onAnswer} />;
    case 'iceCream':
      return <IceCreamView question={question} onAnswer={onAnswer} />;
    case 'oneStroke':
      return <OneStrokeView question={question} onAnswer={onAnswer} />;
  }
}
