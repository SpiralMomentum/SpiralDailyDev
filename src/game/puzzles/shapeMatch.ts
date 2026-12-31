import type { DifficultyLevel } from '@/game/difficulty';
import type { PuzzleDefinition, ShapeId, ShapeMatchA, ShapeMatchQ } from './types';

export const ALL_SHAPES: readonly ShapeId[] = ['circle', 'square', 'triangle', 'star', 'heart', 'diamond'];

const PAIRS: Record<DifficultyLevel, number> = { 1: 2, 2: 3, 3: 3, 4: 4, 5: 4 };

export const shapeMatch: PuzzleDefinition<ShapeMatchQ, ShapeMatchA> = {
  kind: 'shapeMatch',

  generate(rng, level) {
    const shapes = rng.shuffle(ALL_SHAPES).slice(0, PAIRS[level]);
    return {
      kind: 'shapeMatch',
      items: shapes.map((shape, i) => ({ id: `item-${i}`, shape })),
      slots: rng.shuffle(shapes).map((shape, i) => ({ id: `slot-${i}`, shape })),
    };
  },

  check(question, answer) {
    if (answer.length !== question.items.length) return false;
    const usedItems = new Set<string>();
    const usedSlots = new Set<string>();
    for (const { itemId, slotId } of answer) {
      const item = question.items.find((i) => i.id === itemId);
      const slot = question.slots.find((s) => s.id === slotId);
      if (!item || !slot || item.shape !== slot.shape) return false;
      if (usedItems.has(itemId) || usedSlots.has(slotId)) return false;
      usedItems.add(itemId);
      usedSlots.add(slotId);
    }
    return true;
  },
};
