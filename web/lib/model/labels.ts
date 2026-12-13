import type { ModelState, ModelStatus } from './setup';

/** Copy the status labels need, shared by onboarding, Settings and Dashboard. */
export type ModelLabelCopy = {
  modelSourceOperator: string;
  modelSourceSaved: string;
  modelSourceBundled: string;
  modelSourceNone: string;
  modelStateVerified: string;
  modelStateNotConfigured: string;
  modelStateUnreachable: string;
  modelStateLoading: string;
  modelStateInvalidKey: string;
  modelStateModelMissing: string;
};

export function modelSourceLabel(
  source: ModelStatus['source'] | null | undefined,
  copy: ModelLabelCopy,
): string {
  switch (source) {
    case 'operator':
      return copy.modelSourceOperator;
    case 'saved':
      return copy.modelSourceSaved;
    case 'bundled':
      return copy.modelSourceBundled;
    default:
      return copy.modelSourceNone;
  }
}

export function modelStateLabel(state: ModelState | null | undefined, copy: ModelLabelCopy): string {
  switch (state) {
    case 'verified':
      return copy.modelStateVerified;
    case 'loading':
      return copy.modelStateLoading;
    case 'invalid_key':
      return copy.modelStateInvalidKey;
    case 'model_missing':
      return copy.modelStateModelMissing;
    case 'unreachable':
      return copy.modelStateUnreachable;
    default:
      return copy.modelStateNotConfigured;
  }
}

export function modelTone(state: ModelState | null | undefined): 'success' | 'warning' | 'danger' | 'neutral' {
  if (state === 'verified') return 'success';
  if (state === 'invalid_key' || state === 'model_missing' || state === 'unreachable') return 'danger';
  if (state === 'loading') return 'warning';
  return 'neutral';
}
