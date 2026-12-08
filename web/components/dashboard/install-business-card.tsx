'use client';

import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '@/lib/api';
import { useT } from '@/lib/i18n/use-t';
import type { TeamRoster } from '@/lib/team';

/**
 * The one-business membership summary.
 *
 * A self-hosted install represents a single business, so the dashboard states
 * which business this account belongs to and, for the owner, lists the people
 * with their roles (owner / staff). There is no plan, quota or credit language
 * here; membership is the whole model.
 */
export function InstallBusinessCard() {
  const { locale } = useT();
  const en = locale === 'en';
  const roster = useQuery({
    queryKey: ['team-roster'],
    queryFn: () => apiFetch<TeamRoster>('/api/team/members', { cache: 'no-store' }),
    retry: false,
    staleTime: 30_000,
  });

  if (roster.isError || !roster.data) return null;
  const { actor, business, members } = roster.data;
  if (!actor) return null;

  const label = (role: string) => role === 'owner' ? (en ? 'Owner' : 'Pemilik') : (en ? 'Staff' : 'Staf');
  const summary = actor.role === 'owner'
    ? (en ? 'You own this business.' : 'Anda pemilik bisnis ini.')
    : (en ? 'You belong to this business as staff.' : 'Anda anggota bisnis ini sebagai staf.');

  return (
    <section
      className="rounded-lg border bg-card px-4 py-3"
      aria-label={en ? 'Your business' : 'Bisnis Anda'}
      data-testid="install-business-card"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="text-sm">
          <span className="font-semibold">{business || (en ? 'This business' : 'Bisnis ini')}</span>
          {' · '}
          <span className="text-muted-foreground">{label(actor.role)}</span>
        </p>
        <p className="text-sm text-muted-foreground">{summary}</p>
      </div>
      {actor.role === 'owner' && (
        <div className="mt-3 border-t pt-3">
          <div className="flex items-baseline justify-between gap-3">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              {en ? `People · ${members.length}` : `Anggota · ${members.length}`}
            </h2>
            <Link href="/settings" className="text-sm font-medium text-primary hover:underline">
              {en ? 'Invite staff' : 'Undang staf'}
            </Link>
          </div>
          <ul className="mt-2 divide-y" data-testid="install-member-list">
            {members.map(member => (
              <li key={`${member.role}:${member.user_id}`} className="flex items-center justify-between gap-3 py-1.5 text-sm">
                <span className="break-all">{member.label}</span>
                <span className="shrink-0 text-muted-foreground">{label(member.role)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
