import { apiFetch } from '@/lib/api';

export type TeamActor = { tenant_id: string; user_id: string; role: 'owner' | 'staff' };
export type TeamSelf = { actor: TeamActor | null; invitations: { id: string; business: string }[] };
export type TeamRoster = {
  actor: TeamActor;
  tenant_id: string;
  members: { user_id: string; role: string; label: string }[];
  invitations?: { id: string; email: string; state: 'invited' | 'active' }[];
};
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
