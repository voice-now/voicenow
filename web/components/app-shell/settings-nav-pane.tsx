'use client';

import { useEffect, useState, type MouseEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Bot,
  Building2,
  CircleHelp,
  KeyRound,
  MessageSquareText,
  Settings2,
  ShieldCheck,
  Users,
  type LucideIcon,
} from 'lucide-react';
import { fetchTeamSelf } from '@/lib/team';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

export type SettingsSectionKey = 'business' | 'channels' | 'agents' | 'model' | 'team' | 'privacy' | 'help';

export const SETTINGS_ORDER: SettingsSectionKey[] = [
  'business',
  'channels',
  'agents',
  'model',
  'team',
  'privacy',
  'help',
];

const SECTION_HASH_ALIAS: Record<string, SettingsSectionKey> = { integrations: 'channels' };

/** DOM event dispatched by the nav so the visible panel switches without a reload. */
export const SETTINGS_SECTION_EVENT = 'vn-settings-section';

function resolveSectionFromHash(owner: boolean): SettingsSectionKey {
  if (typeof window === 'undefined') return 'business';
  const normalized = window.location.hash.replace(/^#(?:set-)?/, '');
  const mapped = SECTION_HASH_ALIAS[normalized] ?? normalized;
  if (!SETTINGS_ORDER.includes(mapped as SettingsSectionKey)) return 'business';
  if (mapped === 'model' && !owner) return 'business';
  return mapped as SettingsSectionKey;
}

/**
 * Panel 2 navigation for /settings: all seven sections stacked vertically,
 * with the owner-only AI Model entry revealed after the owner role resolves.
 * The active section syncs with `#set-*`, `hashchange`, and the custom
 * `vn-settings-section` event so SettingsPage renders only the chosen section.
 */
export function SettingsNavPane() {
  const { locale, t } = useT();
  const en = locale === 'en';
  const team = useQuery({ queryKey: ['team-self'], queryFn: fetchTeamSelf, retry: false });
  const isOwner = team.data?.actor?.role === 'owner';
  const [active, setActive] = useState<SettingsSectionKey>('business');

  useEffect(() => {
    const sync = () => setActive(resolveSectionFromHash(isOwner));
    sync();
    window.addEventListener('hashchange', sync);
    window.addEventListener(SETTINGS_SECTION_EVENT, sync);
    return () => {
      window.removeEventListener('hashchange', sync);
      window.removeEventListener(SETTINGS_SECTION_EVENT, sync);
    };
  }, [isOwner]);

  const items: { key: SettingsSectionKey; label: string; icon: LucideIcon }[] = [
    { key: 'business', label: en ? 'Business profile' : 'Profil bisnis', icon: Building2 },
    { key: 'channels', label: en ? 'Channels & Meta' : 'Kanal & Meta', icon: MessageSquareText },
    { key: 'agents', label: en ? 'Agents & API' : 'Agen & API', icon: KeyRound },
    { key: 'team', label: en ? 'Team & notifications' : 'Tim & notifikasi', icon: Users },
    { key: 'privacy', label: en ? 'Privacy & security' : 'Privasi & keamanan', icon: ShieldCheck },
    { key: 'help', label: en ? 'Help' : 'Bantuan', icon: CircleHelp },
  ];
  if (isOwner) {
    items.splice(3, 0, { key: 'model', label: en ? 'AI Model' : 'Model AI', icon: Bot });
  }

  const jump = (event: MouseEvent<HTMLAnchorElement>, key: SettingsSectionKey) => {
    event.preventDefault();
    const hash = `#set-${key}`;
    if (typeof window !== 'undefined') {
      if (window.location.hash !== hash) window.history.replaceState(null, '', hash);
      window.dispatchEvent(new CustomEvent(SETTINGS_SECTION_EVENT, { detail: key }));
    }
    setActive(key);
  };

  return (
    <div className="flex h-full min-h-0 w-full flex-col bg-card" data-testid="settings-nav-pane">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b border-border px-3">
        <Settings2 size={15} aria-hidden className="text-muted-foreground" />
        <span className="truncate text-[13px] font-semibold tracking-[-0.01em]">
          {t.common.nav.items.settings}
        </span>
      </div>
      <nav className="flex-1 overflow-y-auto p-2" aria-label={t.account.settings.sections.navLabel}>
        <ul className="flex flex-col gap-0.5">
          {items.map((item) => {
            const Icon = item.icon;
            const current = active === item.key;
            return (
              <li key={item.key}>
                <a
                  href={`#set-${item.key}`}
                  onClick={(event) => jump(event, item.key)}
                  aria-current={current ? 'page' : undefined}
                  data-active={current ? 'true' : 'false'}
                  data-testid={`settings-nav-${item.key}`}
                  className={cn(
                    'flex min-h-10 w-full items-center gap-2.5 rounded-[8px] border border-transparent px-2.5 py-2 text-[13px] font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground active:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                    current && 'border-[hsl(var(--accent-border))] bg-accent text-primary',
                  )}
                >
                  <Icon size={15} aria-hidden className="shrink-0" />
                  <span className="truncate">{item.label}</span>
                </a>
              </li>
            );
          })}
        </ul>
      </nav>
    </div>
  );
}
