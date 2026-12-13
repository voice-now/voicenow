import { getSupabase } from '@/lib/supabase';

/**
 * Onboarding progress for the model step.
 *
 * The model step is step 3 of the same four-screen wizard the previous preview
 * used, so it keeps the same progress marker (`agent_config.onboarding_step: 5`)
 * and the consent screen's resume logic continues to work. The update merges
 * into `agent_config`; business and template edits are never overwritten.
 */

export const MODEL_ONBOARDING_STEP = 5;

export async function markModelStep(tenantId: string): Promise<void> {
  const supabase = getSupabase();
  const { data, error } = await supabase
    .from('tenants')
    .select('agent_config')
    .eq('id', tenantId)
    .single();
  if (error) throw error;
  const { error: writeError } = await supabase
    .from('tenants')
    .update({
      agent_config: {
        ...((data.agent_config as Record<string, unknown> | null) ?? {}),
        onboarding_step: MODEL_ONBOARDING_STEP,
      },
    })
    .eq('id', tenantId);
  if (writeError) throw writeError;
}
