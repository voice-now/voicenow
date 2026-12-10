import {
  Clock,
  MessageSquare,
  PenLine,
  Play,
  Sparkles,
  Square,
  UserRound,
  Wrench,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

import type { NodeType } from '@/lib/flow/graph-types';

/** The type icon every node surface shares: palette, list row, inspector. */
export const NODE_ICONS: Record<NodeType, LucideIcon> = {
  start: Play,
  say: MessageSquare,
  wait: Clock,
  prompt_agent: Sparkles,
  tool: Wrench,
  update_state: PenLine,
  handoff: UserRound,
  end: Square,
};
