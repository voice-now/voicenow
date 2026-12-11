/**
 * Endpoint configuration shared by the browser clients.
 *
 * Values are resolved per call: the runtime config injected by the root layout
 * wins, and the `NEXT_PUBLIC_*` build-time value is the fallback. See
 * `lib/runtime-env.ts` for why both exist.
 */
export {
  DEFAULT_SUPABASE_URL,
  getApiBase,
  getSupabaseAnonKey,
  getSupabaseUrl,
  resolveRuntimeValue,
  supabaseClientUrl,
  supabaseStorageKey,
} from './runtime-env';
export type { RuntimeEnvValues } from './runtime-env';
