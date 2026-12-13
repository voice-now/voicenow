'use client';

import { useQuery } from '@tanstack/react-query';
import { fetchModelStatus } from './setup';

export const MODEL_STATUS_QUERY_KEY = ['model-status'] as const;

/** One owner-side status read shared by the settings form and the dashboard card. */
export function useModelStatus() {
  return useQuery({
    queryKey: MODEL_STATUS_QUERY_KEY,
    queryFn: () => fetchModelStatus(),
    staleTime: 15_000,
    retry: false,
  });
}
