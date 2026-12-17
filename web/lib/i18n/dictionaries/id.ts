/**
 * Indonesian locale dictionary.
 *
 * English (`en.ts`) is the canonical source of truth for the minimal shared
 * dictionary and its exported type is the contract both locales satisfy.
 * Namespaced Indonesian dictionaries provide the localized page copy.
 */
import { enDict, type Dictionary } from './en';

export type { Dictionary } from './en';

export const dict: Dictionary = {
  ...enDict,
  meta: { lang: 'id' },
};

export default dict;
