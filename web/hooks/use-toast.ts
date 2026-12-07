'use client';

/**
 * Thin wrapper around sonner — keeps existing `useToast` API compatible
 * if we later swap implementations. Use `toast` from `sonner` directly.
 */
import { toast as sonnerToast } from 'sonner';

export const toast = sonnerToast;

export function useToast() {
  return { toast: sonnerToast };
}
