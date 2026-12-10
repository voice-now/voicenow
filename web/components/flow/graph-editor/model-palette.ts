/**
 * The node palette: our seven addable types in the product's order, and the
 * keyboard grammar the menu follows. Pure, so `graph-editor-model` can pin the
 * order and the selection without a DOM.
 */
import type { AddableNodeType } from '@/lib/flow/graph-types';

/**
 * The one order the menu renders. It is deliberately not
 * `ADDABLE_NODE_TYPES` (that list is the schema's, used for enumeration): the
 * palette groups the everyday writing nodes first and End last.
 */
export const PALETTE_TYPES: AddableNodeType[] = [
  'say',
  'prompt_agent',
  'tool',
  'update_state',
  'handoff',
  'wait',
  'end',
];

export type PaletteIntent =
  | { type: 'active'; index: number }
  | { type: 'choose'; index: number }
  | { type: 'close' }
  | { type: 'none' };

/** Map one keydown onto the menu's next state. `active` is the focused row. */
export function paletteIntent(
  key: string,
  active: number,
  count = PALETTE_TYPES.length,
): PaletteIntent {
  if (count <= 0) return { type: 'none' };
  const index = Math.min(Math.max(active, 0), count - 1);
  switch (key) {
    case 'ArrowDown':
      return { type: 'active', index: (index + 1) % count };
    case 'ArrowUp':
      return { type: 'active', index: (index - 1 + count) % count };
    case 'Home':
      return { type: 'active', index: 0 };
    case 'End':
      return { type: 'active', index: count - 1 };
    case 'Enter':
    case ' ':
      return { type: 'choose', index };
    case 'Escape':
    case 'Tab':
      return { type: 'close' };
    default:
      return { type: 'none' };
  }
}
