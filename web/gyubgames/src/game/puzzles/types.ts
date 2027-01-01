import type { DifficultyLevel } from '@/game/difficulty';
import type { Rng } from '@/game/rng';

export type PuzzleKind = 'numberOrder' | 'memoryGrid' | 'shapeMatch' | 'traceShape' | 'iceCream' | 'oneStroke';

export type ShapeId = 'circle' | 'square' | 'triangle' | 'star' | 'heart' | 'diamond';

export interface NumberOrderQ {
  kind: 'numberOrder';
  tiles: { value: number; x: number; y: number }[];
}
export type NumberOrderA = number[];

export interface MemoryGridQ {
  kind: 'memoryGrid';
  size: number;
  targets: number[];
  showMs: number;
}
export type MemoryGridA = number[];

export interface ShapeMatchQ {
  kind: 'shapeMatch';
  items: { id: string; shape: ShapeId }[];
  slots: { id: string; shape: ShapeId }[];
}
export type ShapeMatchA = { itemId: string; slotId: string }[];

export interface TraceShapeQ {
  kind: 'traceShape';
  path: [number, number][];
  tolerance: number;
}
export type TraceShapeA = [number, number][];

export type FlavorId = 'strawberry' | 'vanilla' | 'chocolate' | 'mint' | 'blueberry' | 'mango';

export interface IceCreamQ {
  kind: 'iceCream';
  /** 아래(콘 바로 위)부터 위로. */
  layers: FlavorId[];
  /** 후보 버튼 3개. 한 문제를 푸는 동안 맛과 자리가 바뀌지 않는다. */
  choices: FlavorId[];
}
export type IceCreamA = FlavorId[];

export interface OneStrokeQ {
  kind: 'oneStroke';
  /** 점 격자의 한 변. 점 번호는 행 * size + 열. */
  size: number;
  edges: [number, number][];
  /** 알려 줄 출발점. 어려운 단계는 null. */
  start: number | null;
}
/** 지나간 점 번호의 순서. */
export type OneStrokeA = number[];

export type Question = NumberOrderQ | MemoryGridQ | ShapeMatchQ | TraceShapeQ | IceCreamQ | OneStrokeQ;

export interface PuzzleDefinition<Q, A> {
  kind: PuzzleKind;
  generate(rng: Rng, level: DifficultyLevel): Q;
  check(question: Q, answer: A): boolean;
}
