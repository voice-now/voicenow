'use client';

import * as React from 'react';
import Link from 'next/link';
import { cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Sheet, SheetContent } from '@/components/ui/sheet';
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip';
import { PanelLeft, X } from 'lucide-react';
import { useIsMobile } from '@/hooks/use-mobile';

type SidebarContextValue = {
  open: boolean;
  setOpen: (open: boolean) => void;
  collapsed: boolean;
  setCollapsed: (v: boolean) => void;
  isMobile: boolean;
};

const SidebarContext = React.createContext<SidebarContextValue | null>(null);

export function useSidebar() {
  const ctx = React.useContext(SidebarContext);
  if (!ctx) throw new Error('useSidebar must be used within SidebarProvider');
  return ctx;
}

export function SidebarProvider({ children }: { children: React.ReactNode }) {
  const isMobile = useIsMobile();
  const [open, setOpen] = React.useState(false);
  const [collapsed, setCollapsed] = React.useState(false);

  // Sync collapsed with localStorage — migrated from voicenow:* to voice-now:*
  React.useEffect(() => {
    const saved = localStorage.getItem('voice-now:sidebar-collapsed') ?? localStorage.getItem('voicenow:sidebar-collapsed');
    if (saved) setCollapsed(saved === '1');
  }, []);
  React.useEffect(() => {
    localStorage.setItem('voice-now:sidebar-collapsed', collapsed ? '1' : '0');
  }, [collapsed]);

  return (
    <SidebarContext.Provider
      // Mobile drawer selalu expanded: collapsed dipaksa false di bawah 768px
      // supaya drawer tidak terbuka icon-only tanpa label karena state desktop.
      value={{ open, setOpen, collapsed: isMobile ? false : collapsed, setCollapsed, isMobile }}
    >
      <TooltipProvider delayDuration={0}>{children}</TooltipProvider>
    </SidebarContext.Provider>
  );
}

export function Sidebar({ children, className, testId }: { children: React.ReactNode; className?: string; testId?: string }) {
  const { open, setOpen, collapsed, isMobile } = useSidebar();

  if (isMobile) {
    return (
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="left" className={cn('p-0 w-[300px] bg-sidebar border-sidebar-border', className)}>
          <div className="flex h-full flex-col" data-testid={testId}>{children}</div>
        </SheetContent>
      </Sheet>
    );
  }

  return (
    <aside
      data-collapsed={collapsed}
      data-testid={testId}
      className={cn(
        'hidden md:flex shrink-0 flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-[width] duration-300',
        collapsed ? 'w-[68px]' : 'w-[268px]',
        className
      )}
    >
      <ScrollArea className="flex-1">
        <div className="flex h-full flex-col">{children}</div>
      </ScrollArea>
    </aside>
  );
}

// Toggle collapse/expand sidebar. CR-12 — toggle kini hidup di TOPBAR
// (app-header / admin header), bukan di sidebar: tetap terlihat di atas
// saat sidebar ciut. Di mobile komponen ini return null (drawer pakai
// SidebarTrigger); di desktop cukup satu tombol di header.
export function SidebarCollapseToggle({ className }: { className?: string }) {
  const { t } = useT();
  const { collapsed, setCollapsed, isMobile } = useSidebar();
  if (isMobile) return null;
  const button = (
    <Button
      variant="ghost"
      size="icon"
      className={cn('h-8 w-8 shrink-0 text-sidebar-foreground hover:bg-sidebar-accent', className)}
      onClick={() => setCollapsed(!collapsed)}
      aria-label={collapsed ? t.common.shell.expandSidebar : t.common.shell.collapseSidebar}
    >
      <PanelLeft size={16} />
    </Button>
  );
  if (collapsed) {
    return (
      <Tooltip>
        <TooltipTrigger asChild>{button}</TooltipTrigger>
        <TooltipContent side="right" className="font-medium">{t.common.shell.expandSidebar}</TooltipContent>
      </Tooltip>
    );
  }
  return button;
}

export function SidebarHeader({ children, className }: { children: React.ReactNode; className?: string }) {
  const { collapsed } = useSidebar();
  return (
    <div
      className={cn(
        'flex h-[64px] shrink-0 items-center border-b border-sidebar-border',
        collapsed ? 'justify-center px-2' : 'gap-3 px-3',
        className
      )}
    >
      {children}
    </div>
  );
}

export function SidebarContent({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn('flex-1 px-2 py-4 space-y-6 overflow-y-auto', className)}>{children}</div>;
}

export function SidebarFooter({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn('border-t border-sidebar-border p-3 shrink-0', className)}>{children}</div>;
}

export function SidebarGroup({ label, children }: { label?: string; children: React.ReactNode }) {
  const { collapsed } = useSidebar();
  return (
    <div className="space-y-1">
      {label && !collapsed && (
        <p className="px-2 text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">{label}</p>
      )}
      <div className="space-y-1">{children}</div>
    </div>
  );
}

export function SidebarMenuItem({
  icon: Icon,
  label,
  active,
  href,
  badge,
  onClick,
}: {
  icon?: React.ElementType;
  label: string;
  active?: boolean;
  href?: string;
  badge?: string | number;
  onClick?: () => void;
}) {
  const { collapsed } = useSidebar();
  // CR-13 — Link (bukan <a>): navigasi client-side — shell (sidebar+topbar)
  // tidak remount, gate Auth/Onboarding tidak jalan ulang, tidak ada spinner
  // "Memuat…" per klik nav. <a> polos memicu full reload per klik.
  const content = (
    <Link
      href={href ?? '#'}
      onClick={onClick}
      prefetch={href ? undefined : false}
      data-active={active}
      aria-current={active ? 'page' : undefined}
      aria-label={label}
      className={cn(
        'relative flex items-center gap-3 rounded-md px-2.5 py-2 text-sm transition-colors',
        collapsed ? 'justify-center' : 'justify-start',
        active
          ? 'bg-sidebar-accent text-sidebar-accent-foreground font-medium'
          : 'text-sidebar-foreground/80 hover:bg-sidebar-accent hover:text-sidebar-accent-foreground'
      )}
    >
      {Icon ? (
        <span className={collapsed && badge ? 'relative' : undefined}>
          <Icon size={18} className={cn('shrink-0', active ? 'text-sidebar-foreground' : 'text-sidebar-foreground/50')} />
          {collapsed && badge && (
            <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-medium leading-none text-primary-foreground ring-2 ring-sidebar">{Number(badge) > 9 ? '9+' : String(badge)}</span>
          )}
        </span>
      ) : null}
      {!collapsed && <span className="truncate flex-1 text-left">{label}</span>}
      {!collapsed && badge && (
        <span className="shrink-0 rounded-full bg-brand/15 text-brand text-[11px] px-1.5 py-0.5 font-semibold">{badge}</span>
      )}
      {/* CR-02 — indikator item aktif: bar brand di tepi kiri (docs/16 v2) */}
      {active && <span aria-hidden className="absolute left-0 top-1.5 bottom-1.5 w-0.5 rounded-full bg-brand" />}
    </Link>
  );

  if (collapsed) {
    return (
      <Tooltip>
        <TooltipTrigger asChild>{content}</TooltipTrigger>
        <TooltipContent side="right" className="font-medium">{label}</TooltipContent>
      </Tooltip>
    );
  }
  return content;
}

export function SidebarTrigger({ className }: { className?: string }) {
  const { t } = useT();
  const { setOpen } = useSidebar();
  // Selalu dirender dan disembunyikan via CSS (md:hidden) — bukan gate JS
  // useIsMobile — supaya hamburger langsung ada di paint pertama mobile.
  return (
    <Button variant="ghost" size="icon" className={cn('h-9 w-9 md:hidden', className)} onClick={() => setOpen(true)} aria-label={t.common.shell.openSidebar}>
      <PanelLeft size={18} />
    </Button>
  );
}

export function SidebarInset({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn('flex min-w-0 flex-1 flex-col bg-background', className)}>{children}</div>;
}
