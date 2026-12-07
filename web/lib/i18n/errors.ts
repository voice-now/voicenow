import type { CommonDict } from './dictionaries/common.id';
import { ApiError } from '@/lib/api';

/**
 * Pesan auth Supabase datang dalam bahasa Inggris mentah ("Invalid login credentials").
 * Petakan lewat AuthError.code; fallback ke pesan asli supaya kode baru tetap informatif.
 */
export function authErrorMessage(e: unknown, m: CommonDict['authError']): string {
  const code = (e as { code?: string } | null)?.code ?? '';
  switch (code) {
    case 'invalid_credentials':
    case 'invalid_grant':
      return m.invalidCredentials;
    case 'email_not_confirmed':
      return m.emailNotConfirmed;
    case 'user_already_exists':
    case 'email_exists':
      return m.userExists;
    case 'weak_password':
      return m.weakPassword;
    case 'over_email_send_rate_limit':
    case 'over_request_rate_limit':
      return m.rateLimited;
    case 'same_password':
      return m.samePassword;
  }
  const msg = e instanceof Error ? e.message : String(e ?? '');
  return msg || m.generic;
}

/** ApiError → kalimat per status. Detail mentah backend disimpan terpisah (ApiError.detail). */
export function apiErrorMessage(e: unknown, m: CommonDict['httpError']): string {
  if (!(e instanceof ApiError)) return e instanceof Error ? e.message || m.generic : m.generic;
  switch (e.status) {
    case 0:
      return m.network;
    case 401:
      return m.unauthorized;
    case 403:
      return m.forbidden;
    case 404:
      return m.notFound;
    case 413:
      return m.tooLarge;
    case 429:
      return m.rateLimited;
  }
  return e.status >= 500 ? m.server : m.generic;
}

/** Detail mentah dari backend — ditampilkan kecil/muted untuk support, bukan sebagai pesan utama. */
export function apiErrorDetail(e: unknown): string {
  return e instanceof ApiError ? e.detail : '';
}
