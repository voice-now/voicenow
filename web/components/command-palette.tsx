'use client';

import { useEffect, useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { useTickets } from '@/lib/queries';
import { Bot, Search } from 'lucide-react';
import Fuse from 'fuse.js';
import { AGENT_STUDIO_TABS } from '@/lib/agent-features';
import { homeNavItem, navItemLabel, navItems } from '@/lib/nav-config';
import { useT } from '@/lib/i18n/use-t';

/**
 * Command palette `⌘K` / `Ctrl+K`.
 *
 * Tujuan yang ditawarkan = `navConfig` kanonik + `/dashboard` (monogram rail),
 * ditambah tab Agent Studio sebagai tujuan sekunder saat dicari. Route lama
 * seperti panggilan suara, broadcast, atau realtime tidak pernah diiklankan di
 * sini — `navConfig` sudah tidak memuatnya, dan pencarian halaman hanya membaca
 * daftar ini.
 */
const DEEP_PAGES = AGENT_STUDIO_TABS.map((tab) => ({
  href: tab.href,
  label: tab.label,
  icon: Bot,
}));

function safeName(slotsJson: string): string {
  try { const o = JSON.parse(slotsJson || '{}'); return String(o.nama || o.name || ''); } catch { return ''; }
}

export function CommandPalette() {
  const { t } = useT();
  const nav = t.common.nav;
  const statusLabel = (s: string) => t.common.ticketStatus[s as keyof typeof t.common.ticketStatus] || s;
  const PAGES = useMemo(
    () => [homeNavItem, ...navItems].map((item) => ({
      href: item.href,
      label: navItemLabel(item, nav),
      icon: item.icon,
    })),
    [nav],
  );
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const router = useRouter();
  const { data: tickets = [] } = useTickets({} as never);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const fuse = useMemo(() => {
    const items = (tickets as any[]).map((tk: any) => ({
      ...tk,
      __name: safeName(tk.slots_json),
    }));
    return new Fuse(items, { keys: ['__name', 'vertical', 'status', 'id'], threshold: 0.35, includeScore: true });
  }, [tickets]);

  const results = useMemo(() => {
    if (!q) return [];
    return fuse.search(q).slice(0, 6).map(r => r.item as any);
  }, [q, fuse]);

  const pageResults = useMemo(() => {
    if (!q) return PAGES;
    const low = q.toLowerCase();
    const seen = new Set<string>();
    return [...PAGES, ...DEEP_PAGES]
      .filter((p) => {
        if (seen.has(p.href)) return false;
        seen.add(p.href);
        return p.label.toLowerCase().includes(low) || p.href.includes(low);
      })
      .slice(0, 8);
  }, [q, PAGES]);

  const go = (href: string) => {
    setOpen(false);
    setQ('');
    router.push(href);
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="vn-search-trigger"
        // Nama aksesibel harus memuat teks yang terlihat ("Cari ⌘K"); kalau hanya
        // "Cari", axe menandai label-content-name-mismatch di semua layar console.
        aria-label={`${t.common.shell.searchQuick} ⌘K`}
        title={t.common.shell.searchQuickHint}
      >
        <Search size={14} aria-hidden />
        <span className="vn-search-text">{t.common.shell.searchQuick}</span>
        <span className="vn-kbd" aria-hidden>⌘K</span>
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="p-0 gap-0 max-w-[640px] overflow-hidden">
          <DialogTitle className="sr-only">{t.common.shell.search}</DialogTitle>
          <div className="flex items-center gap-2 border-b px-4 py-3">
            <Search size={16} className="text-muted-foreground" />
            <Input
              autoFocus
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={t.common.palette.placeholder}
              className="border-0 shadow-none focus-visible:ring-0 h-7 px-0"
            />
            <kbd className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs border hidden sm:inline">ESC</kbd>
          </div>
          <div className="max-h-[50vh] overflow-y-auto p-2">
            {q === '' ? (
              <div className="space-y-3">
                <div>
                  <p className="px-2 py-1 text-xs font-semibold text-muted-foreground">{t.common.palette.pages}</p>
                  <div className="space-y-1">
                    {PAGES.map((p) => (
                      <button key={p.href} onClick={() => go(p.href)} className="w-full flex items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-secondary text-left">
                        <p.icon size={14} className="text-muted-foreground" /> {p.label}
                        <span className="ml-auto text-xs text-muted-foreground">{p.href}</span>
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <p className="px-2 py-1 text-xs font-semibold text-muted-foreground">{t.common.palette.tips}</p>
                  <p className="px-3 py-2 text-sm text-muted-foreground">{t.common.palette.tipsDesc}</p>
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                {pageResults.length > 0 && (
                  <div>
                    <p className="px-2 py-1 text-xs font-semibold text-muted-foreground">{t.common.palette.pages}</p>
                    {pageResults.map((p) => (
                      <button key={p.href} onClick={() => go(p.href)} className="w-full flex items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-secondary text-left">
                        <p.icon size={14} /> {p.label}
                        <span className="ml-auto text-xs text-muted-foreground">{p.href}</span>
                      </button>
                    ))}
                  </div>
                )}
                {results.length > 0 && (
                  <div>
                    <p className="px-2 py-1 text-xs font-semibold text-muted-foreground">{t.common.palette.bookings}</p>
                    {results.map((ticket: any) => (
                      <button key={ticket.id} onClick={() => go(`/reservations?ticket=${ticket.id}`)} className="w-full flex items-center gap-3 rounded-md px-3 py-2 text-sm hover:bg-secondary text-left">
                        <span className="font-mono text-xs text-muted-foreground">#{ticket.id}</span>
                        <span className="font-medium truncate">{safeName(ticket.slots_json) || t.common.palette.noName}</span>
                        <span className="ml-auto text-xs text-muted-foreground">{statusLabel(ticket.status)}</span>
                      </button>
                    ))}
                  </div>
                )}
                {pageResults.length === 0 && results.length === 0 && (
                  <p className="px-3 py-8 text-sm text-muted-foreground text-center">{t.common.palette.noResultsFor.replace('{q}', q)}</p>
                )}
              </div>
            )}
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
