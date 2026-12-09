import type { RuntimeEnvValues } from './runtime-env';

/**
 * Runtime endpoint values for the browser, read from the process serving the
 * request. `PUBLIC_*` is the runtime override (an empty string means
 * same-origin); the `NEXT_PUBLIC_*` value is the build-time fallback that
 * deployments such as Render already provide at runtime too.
 *
 * Must only be imported from server code: it reads `process.env` at request
 * time instead of relying on the build-time inlining of `NEXT_PUBLIC_*`.
 */
export function runtimeEnvOverrides(env: NodeJS.ProcessEnv = process.env): RuntimeEnvValues {
  const values: RuntimeEnvValues = {};

  const supabaseUrl = env.PUBLIC_SUPABASE_URL ?? env.NEXT_PUBLIC_SUPABASE_URL;
  if (supabaseUrl !== undefined) values.supabaseUrl = supabaseUrl.trim();

  const supabaseAnonKey = env.PUBLIC_SUPABASE_ANON_KEY || env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (supabaseAnonKey) values.supabaseAnonKey = supabaseAnonKey.trim();

  const apiBaseUrl = env.PUBLIC_API_BASE_URL ?? env.NEXT_PUBLIC_API_BASE_URL;
  if (apiBaseUrl !== undefined) values.apiBaseUrl = apiBaseUrl.trim();

  return values;
}

/** Serialise the values for an inline script, escaping `<` so `</script>` cannot break out. */
export function runtimeEnvScript(values: RuntimeEnvValues): string {
  return `window.__ENV__=${JSON.stringify(values).replace(/</g, '\\u003c')}`;
}
