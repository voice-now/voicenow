'use client';

import Link from 'next/link';
import type { LucideIcon } from 'lucide-react';
import { Bot, CircleCheck, Inbox, UserRound } from 'lucide-react';

import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

/**
 * Contextual secondary pane (240–260px) — DESIGN.md §4 pane kedua.
 *
 * Pane ini hanya mengurus filter antrean `/inbox` (`Live Queue`, antrean cepat).
 * Agent Studio dan Pengaturan memakai Clean Underline Tabs mendatar di dalam
 * workspace, jadi pane vertikal tidak menduplikasi sub-navigasi mereka.
 *
 * Pane tersembunyi di ≤900px lewat CSS (`hidden min-[901px]:flex`) dan
 * diciutkan menjadi `w-0` lewat `⌘B`/`Ctrl+B` dari ConsoleShell.
 */

type PaneSection = 'inbox';

const INBOX_FILTERS: { href: string; label: string; icon: LucideIcon }[] = [
  { href: '/inbox?filter=all', label: 'All', icon: Inbox },
  { href: '/inbox?filter=needs_human', label: 'Needs human', icon: UserRound },
  { href: '/inbox?filter=ai_handling', label: 'AI handling', icon: Bot },
  { href: '/inbox?filter=closed', label: 'Closed', icon: CircleCheck },
];

function sectionFor(pathname: string): PaneSection | null {
  if (pathname === '/inbox' || pathname.startsWith('/inbox/')) return 'inbox';
  return null;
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
  const { t } = useT();
  const section = sectionFor(pathname);
  if (!section) return null;

  const headingLabel = t.common.nav.items.inbox;

  return (
    <aside
      data-testid="secondary-pane"
      data-section={section}
      aria-label={headingLabel}
      aria-hidden={collapsed || undefined}
      className={cn(
        'hidden shrink-0 flex-col bg-card min-[901px]:flex print:hidden',
        collapsed ? 'w-0 overflow-hidden' : 'w-[248px] border-r border-border',
      )}
    >
      {!collapsed && (
        <>
          <div className="flex h-12 shrink-0 items-center gap-2 border-b border-border px-3">
            <Inbox size={15} aria-hidden className="text-muted-foreground" />
            <span className="truncate text-[13px] font-semibold tracking-[-0.01em]">{headingLabel}</span>
          </div>

          <nav className="flex-1 overflow-y-auto p-2" aria-label={headingLabel}>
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
          </nav>
        </>
      )}
    </aside>
  );
}
