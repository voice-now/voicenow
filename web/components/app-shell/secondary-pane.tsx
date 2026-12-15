'use client';

import { AgentsNavPane } from '@/components/agents/agents-nav-pane';
import { OverviewNavPane } from '@/components/dashboard/overview-nav-pane';
import { InboxQueuePane } from '@/components/inbox/inbox-queue-pane';
import { SettingsNavPane } from '@/components/app-shell/settings-nav-pane';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

/**
 * Contextual secondary pane — DESIGN.md §4 Panel 2.
 *
 * Universal 3-pane shell: setiap rute console memasang Panel 2 modular di
 * samping rail 58px tanpa tab mendatar di Panel 3.
 *
 * - `/inbox*` → `InboxQueuePane` selebar 300px (antrean bersama Panel 3).
 * - `/agents*`, `/knowledge*`, `/automations*`, `/realtime*` → `AgentsNavPane`
 *   selebar 248px (Flows & Knowledge Base hidup di dalam Agent Studio).
 * - `/settings*`, `/integrations*`, `/help*` → `SettingsNavPane` 248px.
 * - `/setup`, `/connect` → `OverviewNavPane mode="setup"` 248px.
 * - `/dashboard` dan halaman operasional lama → `OverviewNavPane
 *   mode="dashboard"` 248px.
 *
 * Pane tersembunyi di ≤900px lewat CSS (`hidden min-[901px]:flex`) dan
 * diciutkan menjadi `w-0` lewat `⌘B`/`Ctrl+B` dari ConsoleShell.
 */

type PaneSection = 'inbox' | 'agents' | 'settings' | 'setup' | 'dashboard';

function sectionFor(pathname: string): PaneSection {
  if (pathname === '/inbox' || pathname.startsWith('/inbox/')) return 'inbox';
  if (
    pathname === '/agents' ||
    pathname.startsWith('/agents/') ||
    pathname === '/knowledge' ||
    pathname.startsWith('/knowledge/') ||
    pathname === '/automations' ||
    pathname.startsWith('/automations/') ||
    pathname === '/realtime' ||
    pathname.startsWith('/realtime/')
  ) {
    return 'agents';
  }
  if (
    pathname === '/settings' ||
    pathname.startsWith('/settings/') ||
    pathname === '/integrations' ||
    pathname.startsWith('/integrations/') ||
    pathname === '/help' ||
    pathname.startsWith('/help/')
  ) {
    return 'settings';
  }
  if (
    pathname === '/setup' ||
    pathname.startsWith('/setup/') ||
    pathname === '/connect' ||
    pathname.startsWith('/connect/')
  ) {
    return 'setup';
  }
  return 'dashboard';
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
  const en = locale === 'en';
  const heading =
    section === 'inbox'
      ? t.common.nav.items.inbox
      : section === 'agents'
        ? t.common.nav.items.agents
        : section === 'settings'
          ? t.common.nav.items.settings
          : section === 'setup'
            ? (en ? 'Setup' : 'Penyiapan')
            : (en ? 'Overview' : 'Ringkasan');

  return (
    <aside
      data-testid="secondary-pane"
      data-section={section}
      aria-label={heading}
      aria-hidden={collapsed || undefined}
      className={cn(
        'hidden shrink-0 flex-col bg-card min-[901px]:flex print:hidden',
        collapsed
          ? 'w-0 overflow-hidden'
          : section === 'inbox'
            ? 'w-[300px] border-r border-border'
            : 'w-[248px] border-r border-border',
      )}
    >
      {!collapsed && (
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          {section === 'inbox' && <InboxQueuePane />}
          {section === 'agents' && <AgentsNavPane pathname={pathname} />}
          {section === 'settings' && <SettingsNavPane />}
          {section === 'setup' && <OverviewNavPane mode="setup" />}
          {section === 'dashboard' && <OverviewNavPane mode="dashboard" />}
        </div>
      )}
    </aside>
  );
}
