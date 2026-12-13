'use client';

import Link from 'next/link';
import type { LucideIcon } from 'lucide-react';
import {
  AudioLines,
  BookOpen,
  Bot,
  Building2,
  CircleCheck,
  CircleHelp,
  FlaskConical,
  Gauge,
  Inbox,
  KeyRound,
  Layers,
  MessageSquareText,
  Plug,
  Settings as SettingsIcon,
  ShieldCheck,
  UserRound,
  Users,
  Workflow,
  Wrench,
} from 'lucide-react';

import { AGENT_STUDIO_TABS } from '@/lib/agent-features';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

/**
 * Contextual secondary pane (240–260px) — DESIGN.md §4 pane kedua.
 *
 * Pane ini hanya mengurus sub-navigasi konteks halaman yang sedang dibuka:
 * - `/inbox`        → filter antrean cepat.
 * - `/agents/*`     → sepuluh tab Agent Studio (`AGENT_STUDIO_TABS`).
 * - `/settings`     → anchor bagian Pengaturan (`#set-business` … `#set-help`).
 *
 * Editor graf `/agents/alur/graf` sengaja tidak mendapat pane (kanvas penuh).
 * Pane tersembunyi di ≤900px lewat CSS (`hidden min-[901px]:flex`) dan
 * disembunyikan `⌘B`/`Ctrl+B` lewat prop `collapsed` dari ConsoleShell.
 */

type PaneSection = 'inbox' | 'agents' | 'settings';

const AGENT_TAB_ICONS: Record<string, LucideIcon> = {
  '/agents/galeri': Layers,
  '/agents/config': UserRound,
  '/agents/alur': Workflow,
  '/agents/suara': AudioLines,
  '/agents/pengaman': ShieldCheck,
  '/agents/aksi': Plug,
  '/agents/tools': Wrench,
  '/agents/pengetahuan': BookOpen,
  '/agents/evaluasi': Gauge,
  '/agents/uji': FlaskConical,
};

const INBOX_FILTERS: { href: string; label: string; icon: LucideIcon }[] = [
  { href: '/inbox?filter=all', label: 'All', icon: Inbox },
  { href: '/inbox?filter=needs_human', label: 'Needs human', icon: UserRound },
  { href: '/inbox?filter=ai_handling', label: 'AI handling', icon: Bot },
  { href: '/inbox?filter=closed', label: 'Closed', icon: CircleCheck },
];

function sectionFor(pathname: string): PaneSection | null {
  if (pathname === '/inbox' || pathname.startsWith('/inbox/')) return 'inbox';
  if (pathname === '/settings' || pathname.startsWith('/settings/')) return 'settings';
  if (pathname === '/agents' || pathname.startsWith('/agents/')) return 'agents';
  return null;
}

function isAgentTabActive(pathname: string, match: string[]): boolean {
  return match.some((href) => pathname === href || pathname.startsWith(href + '/'));
}

function rowClass(active = false): string {
  return cn(
    'flex min-h-9 items-center gap-2.5 rounded-[8px] border border-transparent px-2.5 text-[13px] font-medium text-muted-foreground',
    'transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
    active && 'border-[hsl(var(--accent-border,var(--vn-accent-line)))] bg-accent text-primary',
  );
}

export function SecondaryPane({
  pathname,
  collapsed = false,
}: {
  pathname: string;
  collapsed?: boolean;
}) {
  const { t, locale } = useT();
  const section = sectionFor(pathname);
  if (!section || collapsed) return null;

  const nav = t.common.nav;
  const settings = t.account.settings;
  const headings: Record<PaneSection, { label: string; icon: LucideIcon }> = {
    inbox: { label: nav.items.inbox, icon: Inbox },
    agents: { label: nav.items.agents, icon: Bot },
    settings: { label: nav.items.settings, icon: SettingsIcon },
  };
  const heading = headings[section];
  const HeadingIcon = heading.icon;

  const settingsLinks = [
    { id: 'set-business', label: settings.sections.business, icon: Building2 },
    { id: 'set-channels', label: settings.sections.channels, icon: MessageSquareText },
    { id: 'set-agents', label: locale === 'en' ? 'Agents & API' : 'Agen & API', icon: KeyRound },
    { id: 'set-team', label: settings.sections.team, icon: Users },
    { id: 'set-privacy', label: settings.sections.privacy, icon: ShieldCheck },
    { id: 'set-help', label: settings.sections.help, icon: CircleHelp },
  ];

  return (
    <aside
      data-testid="secondary-pane"
      data-section={section}
      aria-label={heading.label}
      className="hidden w-[248px] shrink-0 flex-col border-r border-border bg-card min-[901px]:flex print:hidden"
    >
      <div className="flex h-12 shrink-0 items-center gap-2 border-b border-border px-3">
        <HeadingIcon size={15} aria-hidden className="text-muted-foreground" />
        <span className="truncate text-[13px] font-semibold tracking-[-0.01em]">{heading.label}</span>
      </div>

      <nav className="flex-1 overflow-y-auto p-2" aria-label={heading.label}>
        {section === 'inbox' && (
          <ul className="flex flex-col gap-0.5">
            {INBOX_FILTERS.map((filter) => {
              const Icon = filter.icon;
              return (
                <li key={filter.href}>
                  <Link href={filter.href} className={rowClass()}>
                    <Icon size={14} aria-hidden className="shrink-0" />
                    <span className="truncate">{filter.label}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}

        {section === 'agents' && (
          <ul className="flex flex-col gap-0.5">
            {AGENT_STUDIO_TABS.map((tab) => {
              const Icon = AGENT_TAB_ICONS[tab.href] ?? Bot;
              const active = isAgentTabActive(pathname, tab.match);
              return (
                <li key={tab.href}>
                  <Link
                    href={tab.href}
                    className={rowClass(active)}
                    aria-current={active ? 'page' : undefined}
                  >
                    <Icon size={14} aria-hidden className="shrink-0" />
                    <span className="truncate">{tab.label}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}

        {section === 'settings' && (
          <ul className="flex flex-col gap-0.5">
            {settingsLinks.map((item) => {
              const Icon = item.icon;
              return (
                <li key={item.id}>
                  <Link href={`/settings#${item.id}`} className={rowClass()}>
                    <Icon size={14} aria-hidden className="shrink-0" />
                    <span className="truncate">{item.label}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </nav>
    </aside>
  );
}
