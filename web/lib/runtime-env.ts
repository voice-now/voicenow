/**
 * Browser endpoints for a self-hosted install.
 *
 * `NEXT_PUBLIC_*` values are frozen into the browser bundle by `next build`, so
 * an operator who changes a host port after the image was built would keep
 * calling the old address. The root layout injects the values that are true for
 * the running container as `window.__ENV__` on every request; the helpers here
 * prefer that runtime value and fall back to the build-time one when the key is
 * absent.
 *
 * An empty runtime `supabaseUrl` or `apiBaseUrl` means "same origin": the
 * Next.js server proxies `/auth/v1`, `/rest/v1` and `/api` to the internal
 * services, so the browser only ever talks to the origin it was loaded from.
 */

export type RuntimeEnvValues = {
  supabaseUrl?: string;
  supabaseAnonKey?: string;
  apiBaseUrl?: string;
};

declare global {
  interface Window {
    __ENV__?: RuntimeEnvValues;
  }
}

// Neutral local/self-host default: `supabase start` exposes the API on :54321.
export const DEFAULT_SUPABASE_URL = 'http://localhost:54321';

function injectedRuntimeEnv(): RuntimeEnvValues | undefined {
  if (typeof window === 'undefined') return undefined;
  return window.__ENV__;
}

function buildTimeEnv(): RuntimeEnvValues {
  return {
    supabaseUrl: process.env.NEXT_PUBLIC_SUPABASE_URL,
    supabaseAnonKey: process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY,
    apiBaseUrl: process.env.NEXT_PUBLIC_API_BASE_URL,
  };
}

/**
 * A runtime value wins when the key is present, including an explicit empty
 * string (same-origin). Only an absent key falls back to the build-time value.
 */
export function resolveRuntimeValue(
  key: keyof RuntimeEnvValues,
  injected: RuntimeEnvValues | undefined,
  buildTime: RuntimeEnvValues,
): string {
  const runtime = injected?.[key];
  if (runtime !== undefined) return runtime.trim();
  return (buildTime[key] ?? '').trim();
}

/** Base for API calls; empty means the dashboard's own origin (proxied `/api`). */
export function getApiBase(): string {
  return resolveRuntimeValue('apiBaseUrl', injectedRuntimeEnv(), buildTimeEnv());
}

/** Configured Supabase URL; empty means the dashboard's own origin (proxied). */
export function getSupabaseUrl(): string {
  return resolveRuntimeValue('supabaseUrl', injectedRuntimeEnv(), buildTimeEnv());
}

export function getSupabaseAnonKey(): string {
  return resolveRuntimeValue('supabaseAnonKey', injectedRuntimeEnv(), buildTimeEnv());
}

/**
 * Absolute Supabase origin for `createClient`: an explicit URL, else this
 * origin (where `/auth/v1` and `/rest/v1` are proxied), else the local default.
 */
export function supabaseClientUrl(): string {
  const configured = getSupabaseUrl();
  if (configured) return configured;
  if (typeof window !== 'undefined') return window.location.origin;
  return DEFAULT_SUPABASE_URL;
}

/**
 * Storage key `@supabase/supabase-js` would derive from the client URL.
 *
 * It is pinned to the build-time Supabase URL instead, so upgrading a
 * deployment to the same-origin proxy does not move the key and sign existing
 * sessions out. The synthetic-auth test path reads the same key the client
 * writes.
 */
export function supabaseStorageKey(): string {
  const buildTime = (process.env.NEXT_PUBLIC_SUPABASE_URL ?? '').trim() || DEFAULT_SUPABASE_URL;
  try {
    return `sb-${new URL(buildTime).hostname.split('.')[0]}-auth-token`;
  } catch {
    return '';
  }
}
