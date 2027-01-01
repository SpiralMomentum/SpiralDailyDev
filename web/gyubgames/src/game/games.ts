import type { PuzzleKind } from './puzzles/types';

/** 주소(/games/<id>)와 저장 키로 쓰므로 바꾸지 않는다. 포털에는 이 순서로 보인다. */
export const GAME_IDS = ['brain-puzzle', 'ice-cream-stack', 'one-stroke'] as const;
export type GameId = (typeof GAME_IDS)[number];

/** 게임마다 나오는 퍼즐 종류. 순서가 바뀌면 같은 seed의 문제 열이 달라지므로 고정한다. */
export const GAME_KINDS: Record<GameId, readonly PuzzleKind[]> = {
  'brain-puzzle': ['numberOrder', 'memoryGrid', 'shapeMatch', 'traceShape'],
  'ice-cream-stack': ['iceCream'],
  'one-stroke': ['oneStroke'],
};
