/**
 * Event Embedded Signup yang membawa aset:
 * - `FINISH` = nomor khusus Cloud API (tanpa aplikasi WhatsApp di HP).
 * - `FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING` = coexistence: aplikasi WhatsApp
 *   Business di HP tetap dipakai, Voice Now ikut mengirim dan menerima pesan.
 * Keduanya sah; event FINISH* lain (mis. `FINISH_ONLY_WABA`) tetap belum didukung.
 */
export type SignupEventName = 'FINISH' | 'FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING';
export type SignupAssets = {event: SignupEventName; waba_id: string; phone_number_id: string};
export type SignupEvent = {kind: 'assets'; assets: SignupAssets} | {kind: 'cancel' | 'error' | 'unsupported'};

/** The provider sends asset IDs via postMessage and the code via its SDK callback. */
export function readSignupEvent(origin: string, payload: unknown): SignupEvent | null {
  let source: URL;
  try { source = new URL(origin); } catch { return null; }
  if (source.protocol !== 'https:' || source.port ||
      !['facebook.com','www.facebook.com','web.facebook.com','business.facebook.com'].includes(source.hostname)) return null;
  try {
    const message = typeof payload === 'string' ? JSON.parse(payload) : payload;
    if (!message || message.type !== 'WA_EMBEDDED_SIGNUP') return null;
    if (message.event === 'CANCEL') return {kind:'cancel'};
    if (message.event === 'ERROR') return {kind:'error'};
    const event: unknown = message.event;
    if (event !== 'FINISH' && event !== 'FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING') {
      return typeof event === 'string' && event.startsWith('FINISH') ? {kind:'unsupported'} : null;
    }
    const {waba_id, phone_number_id} = message.data ?? {};
    return (typeof waba_id === 'string' && typeof phone_number_id === 'string' &&
      /^[0-9]{5,30}$/.test(waba_id) && /^[0-9]{5,30}$/.test(phone_number_id))
      ? {kind:'assets', assets: {event, waba_id, phone_number_id}} : {kind:'unsupported'};
  } catch { return null; }
}
