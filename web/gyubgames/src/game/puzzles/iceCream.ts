import type { DifficultyLevel } from '@/game/difficulty';
import type { FlavorId, IceCreamA, IceCreamQ, PuzzleDefinition } from './types';

const FLAVORS: readonly FlavorId[] = ['strawberry', 'vanilla', 'chocolate', 'mint', 'blueberry', 'mango'];
const CHOICES = 3;

const LAYERS: Record<DifficultyLevel, number> = { 1: 3, 2: 4, 3: 5, 4: 6, 5: 7 };

export const iceCream: PuzzleDefinition<IceCreamQ, IceCreamA> = {
  kind: 'iceCream',

  generate(rng, level) {
    const choices = rng.shuffle(FLAVORS).slice(0, CHOICES);
    const layers = Array.from({ length: LAYERS[level] }, () => rng.pick(choices));
    return { kind: 'iceCream', layers, choices };
  },

  check(question, answer) {
    return answer.length === question.layers.length && answer.every((f, i) => f === question.layers[i]);
  },
};
