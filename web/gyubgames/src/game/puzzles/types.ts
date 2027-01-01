import type { DifficultyLevel } from '@/game/difficulty';
import type { Rng } from '@/game/rng';

export type PuzzleKind = 'numberOrder' | 'memoryGrid' | 'shapeMatch' | 'traceShape';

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

export type Question = NumberOrderQ | MemoryGridQ | ShapeMatchQ | TraceShapeQ;

export interface PuzzleDefinition<Q, A> {
  kind: PuzzleKind;
  generate(rng: Rng, level: DifficultyLevel): Q;
  check(question: Q, answer: A): boolean;
}
