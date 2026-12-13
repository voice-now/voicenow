import { getSupabase } from '@/lib/supabase';

/**
 * Data awal bisnis untuk alur `/start`.
 *
 * Kontraknya disalin dari wizard lama (`step-business.tsx`) tanpa perubahan
 * bentuk, supaya RPC publish, dashboard, dan backend melihat data yang sama:
 * insert `tenants` + `agent_config` dengan `language: 'id'` dan
 * `onboarding_step: 1`, lalu `refreshSession()` supaya klaim `tenant_id` di JWT
 * ikut terbit (dibutuhkan langkah QR).
 */

export const VERTICALS = [
  'villa',
  'restaurant',
  'clinic',
  'retail',
  'properti',
  'logistik',
] as const;

export type Vertical = (typeof VERTICALS)[number];

/** Template alur mengikuti jenis bisnis — tidak dipilih ulang di layar lain. */
export const TEMPLATE_BY_VERTICAL: Record<Vertical, string> = {
  villa: 'villa',
  restaurant: 'restoran',
  clinic: 'klinik',
  retail: 'retail',
  properti: 'kustom',
  logistik: 'kustom',
};

export type StartTenant = {
  id: string;
  name: string;
  vertical: string | null;
  status: string;
  config_published_at?: string | null;
  agent_config: Record<string, unknown> | null;
  draft_admin_phone?: string | null;
};

/** Tenant milik user, atau null bila belum ada. */
export async function loadMyTenant(ownerId: string): Promise<StartTenant | null> {
  const supabase = getSupabase();
  const { data, error } = await supabase
    .from('tenants')
    .select('id, name, vertical, status, config_published_at, agent_config, draft_admin_phone:agent_config_draft->>admin_phone')
    .eq('owner_id', ownerId)
    .neq('status', 'deleted')
    .order('created_at', { ascending: true })
    .limit(1);
  if (error) throw error;
  return (data?.[0] as StartTenant | undefined) ?? null;
}

/**
 * Completion is derived from setup progress, not from a written consent row.
 *
 * The last `/start` step (the optional AI model choice) records
 * `onboarding_step: 5`; anything published is complete by definition. Channel
 * and provider gates keep their own scoped consent checks at the point of use.
 *
 * Known limitation (no behaviour change here): stored `5` is shared with the
 * legacy `/onboarding` wizard, where it means "on the Publish screen". See
 * `docs/setup/model-setup.md` for the exact impact and why a no-migration flow
 * distinction is not safe enough to gate routing on yet.
 */
export function hasCompletedStart(tenant: StartTenant): boolean {
  if (tenant.status !== 'draft' || tenant.config_published_at) return true;

  const step = Number(tenant.agent_config?.onboarding_step);
  return step >= 5;
}

/**
 * Simpan nama + jenis bisnis. Membuat tenant `draft` bila belum ada, atau
 * memperbarui yang sudah ada tanpa menimpa bagian `agent_config` lain.
 */
export async function saveBusinessBasics(input: {
  name: string;
  vertical: Vertical;
  existing: StartTenant | null;
}): Promise<StartTenant> {
  const supabase = getSupabase();
  const { data: { session } } = await supabase.auth.getSession();
  if (!session) throw new Error('no-session');

  const name = input.name.trim();
  const vertical = input.vertical;
  const patch = {
    agent_name: name,
    vertical,
    workflow_template: TEMPLATE_BY_VERTICAL[vertical] ?? 'kustom',
  };

  // Single-business install: the tenant is claimed at signup, so onboarding
  // edits the one business instead of creating another. When the install
  // policy refuses the account we surface a typed error to the page.
  let existingId = input.existing?.id;
  if (!existingId) {
    const { ensureInstallIdentity, InstallBlockedError } = await import('@/lib/install');
    const ensured = await ensureInstallIdentity();
    if (ensured && ['refused', 'disabled', 'needs_email'].includes(ensured.status)) {
      const code = ensured.status === 'disabled'
        ? 'signup_disabled'
        : ensured.status === 'refused'
          ? 'install_claimed'
          : 'email_not_verified';
      throw new InstallBlockedError(ensured.status, code, ensured.message ?? 'install-refused');
    }
    const claimed = await loadMyTenant(session.user.id).catch(() => null);
    existingId = claimed?.id;
  }

  if (existingId) {
    const { data: fresh, error: fetchErr } = await supabase
      .from('tenants')
      .select('*')
      .eq('id', existingId)
      .single();
    if (fetchErr) throw fetchErr;
    if (!fresh) throw new Error('tenant-not-found');

    const agentConfig = { ...((fresh.agent_config as Record<string, unknown>) ?? {}), ...patch, onboarding_step: 1 };
    const { data, error } = await supabase
      .from('tenants')
      .update({
        name,
        vertical,
        agent_config: agentConfig,
        updated_at: new Date().toISOString(),
      })
      .eq('id', existingId)
      .select('id, name, vertical, status, agent_config')
      .single();
    if (error) throw error;
    return data as StartTenant;
  }

  const { data, error } = await supabase
    .from('tenants')
    .insert({
      owner_id: session.user.id,
      name,
      vertical,
      status: 'draft',
      agent_config: { ...patch, language: 'id', onboarding_step: 1 },
    })
    .select('id, name, vertical, status, agent_config')
    .single();

  if (error) {
    // LF-017: satu pemilik satu bisnis. Tab kedua / klik ganda = lanjutkan yang ada.
    const resumed = await loadMyTenant(session.user.id).catch(() => null);
    if (resumed) return resumed;
    throw error;
  }

  // LF-054: klaim tenant_id ditulis trigger saat insert; token lama belum memuatnya.
  await supabase.auth.refreshSession().catch(() => undefined);
  return data as StartTenant;
}
