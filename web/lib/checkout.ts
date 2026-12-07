import { apiFetch } from './api';

/** Respons POST /control/v1/invoices atau /invoices/{id}/checkout. pay_url terisi = gateway DOKU. */
export type CheckoutResp = { invoice_id: string; pay_url?: string | null; status?: string };

/** Ada pay_url → pindah ke halaman bayar DOKU (true). Tanpa pay_url = gateway dummy (lokal). */
export function goToPayment(inv: CheckoutResp): boolean {
  if (!inv.pay_url) return false;
  window.location.assign(inv.pay_url);
  return true;
}

/** ?invoice=<uuid> yang ditambahkan callback DOKU saat user kembali ke halaman ini. */
export function returnedInvoice(): string | null {
  if (typeof window === 'undefined') return null;
  const id = new URLSearchParams(window.location.search).get('invoice');
  return id && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id) ? id : null;
}

/** Carry only the invoice UUID through our fixed auth routes, never a supplied return URL. */
export function invoiceReturnPath(path: '/login' | '/onboarding' | '/auth/callback'): string {
  const invoice = returnedInvoice();
  return invoice ? `${path}?invoice=${invoice}` : path;
}

export function clearReturnedInvoice(): void {
  const url = new URL(window.location.href);
  url.searchParams.delete('invoice');
  window.history.replaceState(null, '', `${url.pathname}${url.search}${url.hash}`);
}

/** Setelah kembali dari DOKU: server mengecek status di DOKU bila notifikasi belum tiba.
 *  → 'paid' | 'expired' | 'pending' (masih menunggu setelah batas waktu). */
export async function waitForPayment(invoiceId: string, intervalMs = 5000, timeoutMs = 180000, signal?: AbortSignal): Promise<string> {
  const end = Date.now() + timeoutMs;
  for (;;) {
    const r = await apiFetch<{ status: string }>(`/control/v1/invoices/${invoiceId}/sync`, { method: 'POST', signal });
    if (r.status !== 'pending' || Date.now() >= end) return r.status;
    await new Promise((res) => setTimeout(res, intervalMs));
  }
}
