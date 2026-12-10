'use client';

/** Prop shapes shared by the graph editor components. */
import type { EditorReason } from './model';
import type { GraphDoc, GraphNode } from '@/lib/flow/graph-types';

/** Server messages for one field path (`channel`, `capture[0].key`, …). */
export type FieldMessages = (path: string) => string[];
export type NodeUpdate = (mutate: (node: GraphNode) => void) => void;
export type ChangeDoc = (doc: GraphDoc) => void;
export type Refuse = (reason: EditorReason) => void;
