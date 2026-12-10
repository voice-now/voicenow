/**
 * Document history for the canvas: documents, not diffs, with a bounded stack.
 *
 * `commitDoc` pushes the previous document onto the undo stack, drops any redo
 * branch, and coalesces consecutive text edits to the same field within
 * `COALESCE_MS` so undo does not step letter by letter. Every other action
 * (add, delete, duplicate, rewire, drag, keyboard move) is committed without a
 * key and therefore becomes one entry. Pure: the clock is passed in.
 */
import type { GraphDoc } from '@/lib/flow/graph-types';

export const HISTORY_LIMIT = 50;
export const COALESCE_MS = 600;

export type History = {
  past: GraphDoc[];
  present: GraphDoc;
  future: GraphDoc[];
  /** Path of the last committed edit, kept only to coalesce typing. */
  lastKey: string | null;
  lastAt: number;
};

export type CommitOptions = {
  /** Field path to coalesce on. Omit for a structural action. */
  key?: string | null;
  /** Milliseconds since the epoch; tests pass it, the shell uses Date.now(). */
  at?: number;
};

export function createHistory(doc: GraphDoc): History {
  return { past: [], present: doc, future: [], lastKey: null, lastAt: 0 };
}

export function canUndo(history: History): boolean {
  return history.past.length > 0;
}

export function canRedo(history: History): boolean {
  return history.future.length > 0;
}

function pushBounded(past: GraphDoc[], doc: GraphDoc): GraphDoc[] {
  const next = [...past, doc];
  return next.length > HISTORY_LIMIT ? next.slice(next.length - HISTORY_LIMIT) : next;
}

/**
 * Record `next` as the new present. Same-key edits inside the coalescing
 * window replace the present instead of adding an entry; `redo` is cleared by
 * any commit, coalesced or not.
 */
export function commitDoc(history: History, next: GraphDoc, options: CommitOptions = {}): History {
  if (next === history.present) return history;
  const at = options.at ?? Date.now();
  const key = options.key ?? null;
  const coalesce =
    key !== null &&
    key === history.lastKey &&
    at - history.lastAt <= COALESCE_MS &&
    history.past.length > 0;
  if (coalesce) {
    return { ...history, present: next, future: [], lastKey: key, lastAt: at };
  }
  return {
    past: pushBounded(history.past, history.present),
    present: next,
    future: [],
    lastKey: key,
    lastAt: at,
  };
}

export function undoDoc(history: History): History {
  if (!history.past.length) return history;
  const present = history.past[history.past.length - 1];
  return {
    past: history.past.slice(0, -1),
    present,
    future: [history.present, ...history.future],
    lastKey: null,
    lastAt: 0,
  };
}

export function redoDoc(history: History): History {
  if (!history.future.length) return history;
  const [present, ...future] = history.future;
  return {
    past: pushBounded(history.past, history.present),
    present,
    future,
    lastKey: null,
    lastAt: 0,
  };
}

/**
 * Replace the present without creating history: saving is not an edit, so a
 * save must neither clear the undo stack nor add an entry to it.
 */
export function replacePresent(history: History, doc: GraphDoc): History {
  return { ...history, present: doc, lastKey: null, lastAt: 0 };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/**
 * The path of the single field that changed between two documents, e.g.
 * `nodes.greet.message.text`. Returns `null` for identical documents and
 * the deepest common parent when more than one field changed.
 */
function collectChanges(prev: unknown, next: unknown, path: string, out: string[]): void {
  if (prev === next) return;
  if (Array.isArray(prev) || Array.isArray(next)) {
    if (!Array.isArray(prev) || !Array.isArray(next) || prev.length !== next.length) {
      out.push(path || 'doc');
      return;
    }
    prev.forEach((item, index) => {
      collectChanges(item, next[index], `${path}[${index}]`, out);
    });
    return;
  }
  if (!isRecord(prev) || !isRecord(next)) {
    out.push(path || 'doc');
    return;
  }
  const keys = new Set([...Object.keys(prev), ...Object.keys(next)]);
  for (const key of keys) {
    collectChanges(prev[key], next[key], path ? `${path}.${key}` : key, out);
  }
}

export function changedFieldPath(prev: unknown, next: unknown): string | null {
  const changed: string[] = [];
  collectChanges(prev, next, '', changed);
  const unique = [...new Set(changed)];
  if (!unique.length) return null;
  if (unique.length === 1) return unique[0];
  let prefix = unique[0].split('.');
  for (const path of unique.slice(1)) {
    const parts = path.split('.');
    let index = 0;
    while (index < prefix.length && index < parts.length && prefix[index] === parts[index]) {
      index += 1;
    }
    prefix = prefix.slice(0, index);
  }
  return prefix.length ? prefix.join('.') : 'doc';
}
