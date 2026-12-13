'use client';

import { readPolicy } from '@/lib/policy';
import { getSupabase } from '@/lib/supabase';

/**
 * Whether the signed-in owner already accepted the CURRENT WhatsApp-link
 * consent tuple for this tenant. This only gates the UI at the actual
 * integration; the publish RPC still enforces the same rule server-side.
 *
 * Any read failure returns false (fail closed): the person sees the notice and
 * can decide, instead of connecting with an unverifiable consent state.
 */
export async function hasCurrentWhatsAppConsent(tenantId: string, userId: string): Promise<boolean> {
  try {
    const read = await readPolicy();
    if (!read.ok || read.result.source !== 'api') return false;
    const policy = read.result.policy;
    const { data, error } = await getSupabase()
      .from('consents')
      .select('doc_version, terms_version, privacy_version')
      .eq('tenant_id', tenantId)
      .eq('user_id', userId)
      .eq('kind', 'whatsapp_link')
      .order('accepted_at', { ascending: false })
      .limit(1);
    if (error) return false;
    const row = (data ?? [])[0] as
      | { doc_version?: string; terms_version?: string; privacy_version?: string }
      | undefined;
    return Boolean(
      row
      && row.doc_version === policy.consent_version
      && row.terms_version === policy.terms_version
      && row.privacy_version === policy.privacy_version,
    );
  } catch {
    return false;
  }
}
