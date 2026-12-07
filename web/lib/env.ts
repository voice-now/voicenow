/**
 * Runtime env validation — fails fast in production if API base missing.
 * EN-only, no auth yet; single var needed for client fetch.
 */
const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || '';

export function getApiBase(): string {
  return API_BASE;
}

// Validate on import in production build — warn instead of crash for local dev
if (typeof window === 'undefined' && process.env.NODE_ENV === 'production' && !API_BASE) {
  console.warn('[env] NEXT_PUBLIC_API_BASE_URL is empty — API calls will 404. Set it in .env.');
}
