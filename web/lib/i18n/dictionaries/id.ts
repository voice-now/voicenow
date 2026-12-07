/**
 * Indonesian locale dictionary.
 *
 * English (`en.ts`) is the canonical source of truth and its exported type is
 * the contract every dictionary must satisfy. Indonesian copy is served as a
 * safe fallback to the canonical dictionary until reviewed translations land;
 * this keeps the type exact and prevents outdated commercial or currency copy from
 * leaking into either locale.
 */
import { enDict, type Dictionary } from './en';

export type { Dictionary } from './en';

export const dict: Dictionary = {
  ...enDict,
  meta: { lang: 'id' },
};

export default dict;
