'use client';
import type { OnboardingDict } from '@/lib/i18n/dictionaries/onboarding.id';

/** Detail mentah backend → kalimat siap tampil. Pencocokan tetap pada teks/kode backend (bukan UI).
 *  Dipindah dari step-publish (ONB-L2): provisioning kini dijalankan di langkah 6, jadi
 *  pemetaan error ini dipakai dua komponen. */
export function friendlyErr(msg: string, m: OnboardingDict['publish']['error']): string {
  const low = msg.toLowerCase();
  // FU01-A: server menolak provisioning tanpa consent tuple berlaku (409 consent_required)
  if (low.includes('consent_required')) return m.consentRequired;
  if (low.includes('42501') || low.includes('permission denied') || low.includes('tenants_guard') || low.includes('policy')) return m.activation;
  if (low.includes('nominal tidak sesuai')) return m.amountMismatch;
  if (low.includes('amount') && low.includes('mismatch')) return m.amountMismatch;
  if (low.includes('missing bearer') || low.includes('invalid token') || low.includes('token expired') || low.includes('jwt') || low.includes('unauthorized')) return m.sessionExpired;
  if (low.includes('401')) return m.sessionExpired;
  // 403 ≠ sesi habis (laporan 20 Sep: mapping lama menutupi penyebab asli) —
  // tenant mismatch / refusal gateway → bucket support, detail mentah tetap
  // ditampilkan di bawah pesan utama.
  if (low.includes('403') || low.includes('forbidden') || low.includes('tenant mismatch') || low.includes('tenant not owned')) return m.activation;
  if (low.includes('pembayaran dummy dimatikan') || low.includes('activate failed') || low.includes('create failed') || low.includes('gateway error')) return m.paymentFailed;
  if (low.includes('paket tidak valid') || low.includes('unknown plan') || low.includes('plan_code')) return m.invalidPlan;
  if (low.includes('antrian penuh') || low.includes('queue_full') || low.includes('queue full')) return m.queueFull;
  if (low.includes('docker gagal') || low.includes('docker failed')) return m.dockerFailed;
  if (low.includes('tenant slug') || low.includes('slug invalid')) return m.slugInvalid;
  return msg;
}
