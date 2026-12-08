'use client';
import type { OnboardingDict } from '@/lib/i18n/dictionaries/onboarding.id';

/** Detail mentah backend → kalimat siap tampil. Pencocokan tetap pada teks/kode backend (bukan UI).
 *  A self-hosted install has no checkout, plan or container provisioning, so only
 *  consent, authorization, session and slug failures are mapped; anything else is
 *  shown as the server sent it. */
export function friendlyErr(msg: string, m: OnboardingDict['publish']['error']): string {
  const low = msg.toLowerCase();
  // FU01-A: server menolak penerbitan tanpa consent tuple berlaku (409 consent_required)
  if (low.includes('consent_required')) return m.consentRequired;
  if (low.includes('42501') || low.includes('permission denied') || low.includes('tenants_guard') || low.includes('policy')) return m.activation;
  if (low.includes('missing bearer') || low.includes('invalid token') || low.includes('token expired') || low.includes('jwt') || low.includes('unauthorized')) return m.sessionExpired;
  if (low.includes('401')) return m.sessionExpired;
  // 403 ≠ sesi habis (laporan 20 Sep: mapping lama menutupi penyebab asli) —
  // tenant mismatch / refusal gateway → bucket support, detail mentah tetap
  // ditampilkan di bawah pesan utama.
  if (low.includes('403') || low.includes('forbidden') || low.includes('tenant mismatch') || low.includes('tenant not owned')) return m.activation;
  if (low.includes('tenant slug') || low.includes('slug invalid')) return m.slugInvalid;
  return msg;
}
