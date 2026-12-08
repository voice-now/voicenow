import { apiFetch } from '@/lib/api';

export type TeamActor = { tenant_id: string; user_id: string; role: 'owner' | 'staff' };
export type TeamSelf = { actor: TeamActor | null; invitations: { id: string; business: string }[] };
export type TeamRoster = {
  actor: TeamActor;
  tenant_id: string;
  /** The one business this install represents. */
  business: string | null;
  members: { user_id: string; role: string; label: string }[];
  invitations?: {
    id: string;
    email: string;
    state: 'invited' | 'active';
    has_link?: boolean;
    expires_at?: string | null;
  }[];
};

export type InvitationLink = {
  ok?: boolean;
  email?: string;
  email_sent: boolean;
  email_configured?: boolean;
  invite_url: string;
  expires_at: string;
};

/** Owner-only: create an invitation and return the copyable link. */
export async function inviteStaff(email: string): Promise<InvitationLink> {
  return apiFetch<InvitationLink>('/api/team/invitations', {
    method: 'POST',
    body: JSON.stringify({ email: email.trim() }),
  });
}

/** Owner-only: rotate a pending invitation's single-use link. */
export async function reissueInviteLink(invitationId: string): Promise<InvitationLink> {
  return apiFetch<InvitationLink>(`/api/install/invitations/${encodeURIComponent(invitationId)}`, {
    method: 'POST',
    cache: 'no-store',
  });
}
export async function fetchTeamSelf(): Promise<TeamSelf> {
  try {
    const data = await apiFetch<TeamSelf>('/api/team/self', { cache: 'no-store' });
    if (!data || !('actor' in data) || !Array.isArray(data.invitations) ||
        (data.actor && !['owner','staff'].includes(data.actor.role))) throw new Error('Workspace identity unavailable');
    return data;
  } catch (error) {
    // Older API instances can still serve an existing owner during a rolling
    // deployment. Verify that ownership through RLS before showing owner controls.
    const { getSupabase } = await import('@/lib/supabase');
    const db = getSupabase();
    const { data: session } = await db.auth.getSession();
    const userId = session.session?.user?.id;
    if (userId) {
      const {data} = await db.from('tenants').select('id,owner_id').eq('owner_id',userId)
        .neq('status','deleted').order('created_at',{ascending:true}).limit(1);
      if (data?.[0]?.owner_id === userId && typeof data[0].id === 'string') {
        return {actor:{tenant_id:data[0].id,user_id:userId,role:'owner'},invitations:[]};
      }
    }
    throw error;
  }
}
