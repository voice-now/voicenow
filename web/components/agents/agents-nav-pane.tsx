'use client';

import { Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { toast } from 'sonner';
import {
  AudioLines,
  BookOpen,
  ClipboardCheck,
  FlaskConical,
  IdCard,
  LayoutTemplate,
  ShieldCheck,
  Workflow,
  Wrench,
  type LucideIcon,
} from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { useAgentMe, usePublishAgent } from '@/lib/queries';
import { cn } from '@/lib/utils';

/**
 * Panel 2 Agent Studio: identitas agen ringkas dan navigasi vertikal semua
 * bagian studio. Menggantikan strip tab mendatar dan kartu kepala besar di
 * atas workspace, sehingga Panel 3 bisa mengisi penuh tanpa margin ganda.
 *
 * Sub-tampilan Alur & SOP (`?view=`) dan Uji (`?view=otomatis`) hidup sebagai
 * anak menu, jadi halaman tidak lagi membutuhkan baris tab pil mendatar.
 */

const ROW_CLASS =
  'flex min-h-9 items-center gap-2.5 rounded-[8px] border px-2.5 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80';
const CHILD_CLASS =
  'flex min-h-8 items-center rounded-[8px] border px-2.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80';

function rowClass(active: boolean): string {
  return cn(
    ROW_CLASS,
    active
      ? 'border-[hsl(var(--accent-border,var(--vn-accent-line)))] bg-accent text-primary'
      : 'border-transparent text-muted-foreground hover:bg-muted hover:text-foreground',
  );
}

function childClass(active: boolean): string {
  return cn(
    CHILD_CLASS,
    active
      ? 'border-[hsl(var(--accent-border,var(--vn-accent-line)))] bg-accent text-primary'
      : 'border-transparent text-muted-foreground hover:bg-muted hover:text-foreground',
  );
}

type NavCopy = {
  active: string;
  suspended: string;
  draft: string;
  publish: string;
  publishing: string;
  publishedToast: string;
  publishErrorToast: string;
  testAgent: string;
  template: string;
  identity: string;
  flowSop: string;
  flow: string;
  flowSteps: string;
  sop: string;
  flowGraph: string;
  voice: string;
  guardrails: string;
  tools: string;
  knowledge: string;
  evaluation: string;
  test: string;
  automatedTests: string;
};

const COPY: Record<'en' | 'id', NavCopy> = {
  en: {
    active: 'Active',
    suspended: 'Suspended',
    draft: 'Draft',
    publish: 'Publish',
    publishing: 'Publishing…',
    publishedToast: 'Changes published.',
    publishErrorToast: 'Publication unconfirmed. Reload or retry.',
    testAgent: 'Test agent',
    template: 'Templates',
    identity: 'Identity & greeting',
    flowSop: 'Flow & SOP',
    flow: 'Flow',
    flowSteps: 'Flow steps',
    sop: 'SOP',
    flowGraph: 'Flow graph',
    voice: 'Voice & queue',
    guardrails: 'Guardrails',
    tools: 'Tools',
    knowledge: 'Knowledge Base',
    evaluation: 'Evaluation & topics',
    test: 'Test agent',
    automatedTests: 'Automated tests',
  },
  id: {
    active: 'Aktif',
    suspended: 'Ditangguhkan',
    draft: 'Draf',
    publish: 'Terbitkan',
    publishing: 'Menerbitkan…',
    publishedToast: 'Perubahan diterbitkan.',
    publishErrorToast: 'Publikasi belum terkonfirmasi. Muat ulang atau coba lagi.',
    testAgent: 'Uji agen',
    template: 'Template',
    identity: 'Identitas & sapaan',
    flowSop: 'Alur & SOP',
    flow: 'Alur',
    flowSteps: 'Langkah alur',
    sop: 'SOP',
    flowGraph: 'Grafik alur',
    voice: 'Suara & antrean',
    guardrails: 'Pagar pengaman',
    tools: 'Alat',
    knowledge: 'Pengetahuan',
    evaluation: 'Evaluasi & topik',
    test: 'Uji agen',
    automatedTests: 'Uji otomatis',
  },
};

type StudioNavItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  active: boolean;
  children?: { href: string; label: string; active: boolean }[];
};

function buildNav(pathname: string, rawView: string, copy: NavCopy): StudioNavItem[] {
  const flowActive = pathname.startsWith('/agents/alur');
  const flowView = rawView === 'langkah' || rawView === 'sop' ? rawView : 'alur';
  const testActive = pathname.startsWith('/agents/uji');
  const automatedActive = testActive && rawView === 'otomatis';

  return [
    {
      href: '/agents/galeri',
      label: copy.template,
      icon: LayoutTemplate,
      active: pathname.startsWith('/agents/galeri'),
    },
    {
      href: '/agents/config',
      label: copy.identity,
      icon: IdCard,
      active: pathname.startsWith('/agents/config'),
    },
    {
      href: '/agents/alur',
      label: copy.flowSop,
      icon: Workflow,
      active: flowActive,
      children: [
        {
          href: '/agents/alur',
          label: copy.flow,
          active: pathname === '/agents/alur' && flowView === 'alur',
        },
        {
          href: '/agents/alur?view=langkah',
          label: copy.flowSteps,
          active: pathname === '/agents/alur' && flowView === 'langkah',
        },
        {
          href: '/agents/alur?view=sop',
          label: copy.sop,
          active: pathname === '/agents/alur' && flowView === 'sop',
        },
        {
          href: '/agents/alur/graf',
          label: copy.flowGraph,
          active: pathname === '/agents/alur/graf' || pathname.startsWith('/agents/alur/graf/'),
        },
      ],
    },
    {
      href: '/agents/suara',
      label: copy.voice,
      icon: AudioLines,
      active: pathname.startsWith('/agents/suara'),
    },
    {
      href: '/agents/pengaman',
      label: copy.guardrails,
      icon: ShieldCheck,
      active: pathname.startsWith('/agents/pengaman'),
    },
    {
      href: '/agents/tools',
      label: copy.tools,
      icon: Wrench,
      active: pathname.startsWith('/agents/tools') || pathname.startsWith('/agents/aksi'),
    },
    {
      href: '/agents/pengetahuan',
      label: copy.knowledge,
      icon: BookOpen,
      active: pathname.startsWith('/agents/pengetahuan') || pathname.startsWith('/knowledge'),
    },
    {
      href: '/agents/evaluasi',
      label: copy.evaluation,
      icon: ClipboardCheck,
      active: pathname.startsWith('/agents/evaluasi'),
    },
    {
      href: '/agents/uji',
      label: copy.test,
      icon: FlaskConical,
      active: testActive,
      children: [
        {
          href: '/agents/uji?view=otomatis',
          label: copy.automatedTests,
          active: automatedActive,
        },
      ],
    },
  ];
}

function AgentsNavPaneContent({
  pathname,
  onNavigate,
}: {
  pathname: string;
  onNavigate?: () => void;
}) {
  const { locale } = useT();
  const en = locale === 'en';
  const copy = en ? COPY.en : COPY.id;
  const searchParams = useSearchParams();
  const rawView = searchParams?.get('view') ?? '';
  const { data: me } = useAgentMe();
  const publish = usePublishAgent();

  const displayName = me?.name || 'Agent Studio';
  const statusLabel =
    me?.status === 'active'
      ? copy.active
      : me?.status === 'suspended'
        ? copy.suspended
        : copy.draft;
  const statusTone =
    me?.status === 'active'
      ? 'border-primary/30 bg-accent text-primary'
      : me?.status === 'suspended'
        ? 'border-[hsl(var(--danger-border))] bg-[hsl(var(--danger-soft))] text-[hsl(var(--destructive))]'
        : 'border-border bg-muted text-muted-foreground';
  const showPublish = me?.dirty && !pathname.startsWith('/agents/config');
  const items = buildNav(pathname, rawView, copy);

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col" data-testid="agents-nav-pane">
      <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-border px-3">
        <div className="flex min-w-0 items-center gap-1.5">
          <span className="truncate text-[13px] font-semibold tracking-[-0.01em] text-foreground">
            {displayName}
          </span>
          <Badge
            variant="outline"
            className={cn('shrink-0 rounded-full px-2 py-0 text-[11px] font-medium', statusTone)}
          >
            {statusLabel}
          </Badge>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Button
            asChild
            variant="ghost"
            size="icon"
            className="h-8 w-8 rounded-[8px] text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-2 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Link
              href="/agents/uji"
              onClick={onNavigate}
              aria-label={copy.testAgent}
              title={copy.testAgent}
            >
              <FlaskConical size={15} aria-hidden />
            </Link>
          </Button>
          {showPublish ? (
            <Button
              type="button"
              size="sm"
              className="h-8 px-2.5 text-xs shadow-none focus-visible:ring-2 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-60"
              onClick={() =>
                publish.mutate(undefined, {
                  onSuccess: () => toast.success(copy.publishedToast),
                  onError: () => toast.error(copy.publishErrorToast),
                })
              }
              disabled={publish.isPending}
              data-testid="studio-publish"
            >
              {publish.isPending ? copy.publishing : copy.publish}
            </Button>
          ) : null}
        </div>
      </div>

      <nav aria-label="Agent Studio" className="p-2 flex-1 overflow-y-auto">
        <ul className="flex flex-col gap-0.5">
          {items.map((item) => {
            const Icon = item.icon;
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  onClick={onNavigate}
                  aria-current={item.active ? 'page' : undefined}
                  data-active={item.active ? 'true' : undefined}
                  className={rowClass(item.active)}
                >
                  <Icon size={15} aria-hidden className="shrink-0" />
                  <span className="truncate">{item.label}</span>
                </Link>
                {item.children?.length ? (
                  <ul className="ml-3 mt-0.5 flex flex-col gap-0.5 border-l border-border pl-2">
                    {item.children.map((child) => (
                      <li key={child.href}>
                        <Link
                          href={child.href}
                          onClick={onNavigate}
                          aria-current={child.active ? 'page' : undefined}
                          data-active={child.active ? 'true' : undefined}
                          className={childClass(child.active)}
                        >
                          <span className="truncate">{child.label}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </li>
            );
          })}
        </ul>
      </nav>
    </div>
  );
}

export function AgentsNavPane({ pathname, onNavigate }: { pathname: string; onNavigate?: () => void }) {
  return (
    <Suspense fallback={null}>
      <AgentsNavPaneContent pathname={pathname} onNavigate={onNavigate} />
    </Suspense>
  );
}
