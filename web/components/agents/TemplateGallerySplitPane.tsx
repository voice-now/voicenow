'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  ArrowRight,
  Check,
  Loader2,
  MessagesSquare,
  RefreshCw,
  Search,
  SearchX,
  Sparkles,
  Workflow,
} from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { applyTemplate, fetchTemplate, fetchTemplates } from '@/lib/elevenagents-api';
import type {
  BlueprintWorkflowEdge,
  BlueprintWorkflowNode,
  TemplateDetail,
  TemplateSummary,
} from '@/lib/elevenagents-api';
import { TEMPLATE_VERTICALS } from '@/lib/agent-features';
import { qk } from '@/lib/queries';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

/**
 * Galeri template split-pane.
 *
 * Kiri: cari + filter vertikal + kartu template Indonesia. Kanan: diagram alur
 * yang hanya bisa dibaca atau preview percakapan, lalu "Gunakan template".
 * Diagram sengaja tidak bisa diseret dan tidak punya tombol tambah langkah;
 * pengguna menyunting lewat form di halaman Alur & SOP (Full Guided).
 */

type PaneView = 'diagram' | 'preview';

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';

const STEP_KIND_LABEL: Record<string, string> = {
  converse: 'Percakapan',
  tool: 'Aksi otomatis',
  transfer: 'Alihkan ke staf',
  end: 'Penutup',
};

function TemplateCard({
  template,
  active,
  onSelect,
}: {
  template: TemplateSummary;
  active: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={active}
      data-testid={`template-card-${template.template_id}`}
      className={cn(
        'flex w-full flex-col gap-1 rounded-[10px] border px-3 py-2.5 text-left transition-colors active:opacity-80',
        active
          ? 'border-[hsl(var(--primary))] bg-[hsl(var(--accent))]'
          : 'border-transparent hover:border-[hsl(var(--border))] hover:bg-[hsl(var(--secondary))]',
        FOCUS_RING,
      )}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="truncate text-sm font-semibold text-foreground">{template.name}</span>
      </span>
      <span className="text-[11px] text-muted-foreground">{template.vertical}</span>
      <span className="line-clamp-2 text-xs leading-relaxed text-muted-foreground">{template.tagline}</span>
    </button>
  );
}

function FlowNodeCard({
  node,
  index,
  outgoing,
  labels,
}: {
  node: BlueprintWorkflowNode;
  index: number;
  outgoing: BlueprintWorkflowEdge[];
  labels: Record<string, string>;
}) {
  return (
    <li className="flex gap-3">
      <span className="flex flex-col items-center" aria-hidden>
        <span className="grid size-6 shrink-0 place-items-center rounded-full border border-[hsl(var(--border))] bg-card text-[11px] font-semibold tabular-nums text-muted-foreground">
          {index + 1}
        </span>
        <span className="mt-1 w-px flex-1 bg-[hsl(var(--border))]" />
      </span>
      <div className="min-w-0 flex-1 pb-3">
        <div className="rounded-[10px] border border-[hsl(var(--border))] bg-card px-3 py-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-foreground">{node.label}</span>
            <span className="vn-chip">{STEP_KIND_LABEL[node.type] ?? 'Langkah'}</span>
          </div>
          {node.instruction ? (
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{node.instruction}</p>
          ) : null}
          {outgoing.length ? (
            <ul className="mt-2 space-y-1">
              {outgoing.map((edge) => (
                <li key={`${edge.source}-${edge.target}-${edge.condition ?? ''}`} className="flex items-start gap-1.5 text-[11px] text-muted-foreground">
                  <ArrowRight className="mt-0.5 size-3 shrink-0" aria-hidden />
                  <span>
                    Lanjut ke <span className="font-medium text-foreground">{labels[edge.target] ?? 'langkah berikutnya'}</span>
                    {edge.condition ? ` bila ${edge.condition}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      </div>
    </li>
  );
}

function PreviewTranscript({ turns }: { turns: TemplateDetail['preview_turns'] }) {
  if (!turns.length) {
    return <p className="text-sm text-muted-foreground">Contoh percakapan belum tersedia untuk template ini.</p>;
  }
  return (
    <div className="flex flex-col gap-2">
      {turns.map((turn, index) => (
        <div key={index} className="flex flex-col gap-1.5">
          <p className="vn-utter vn-utter--customer">
            <span className="vn-utter__who">Pelanggan</span>
            <span>{turn.customer}</span>
          </p>
          <p className="vn-utter vn-utter--agent">
            <span className="vn-utter__who">Agen</span>
            <span>{turn.agent}</span>
          </p>
        </div>
      ))}
      <p className="text-[11px] leading-relaxed text-muted-foreground">
        Contoh percakapan dari template. Suara dan jawaban sebenarnya mengikuti pengaturan agen Anda.
      </p>
    </div>
  );
}

export function TemplateGallerySplitPane() {
  const { t } = useT();
  const router = useRouter();
  const queryClient = useQueryClient();
  const detailRequestRef = useRef(0);

  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [note, setNote] = useState('');
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const [query, setQuery] = useState('');
  const [vertical, setVertical] = useState('');
  const [selectedId, setSelectedId] = useState<string>('');

  const [detail, setDetail] = useState<TemplateDetail | null>(null);
  const [flow, setFlow] = useState<{ nodes: BlueprintWorkflowNode[]; edges: BlueprintWorkflowEdge[] }>({ nodes: [], edges: [] });
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [view, setView] = useState<PaneView>('diagram');
  const [applying, setApplying] = useState(false);

  const load = useCallback(async () => {
    setListLoading(true);
    setListError(null);
    try {
      const data = await fetchTemplates();
      setTemplates(data.templates ?? []);
      setNote(data.note ?? '');
      setSelectedId((current) => current || data.templates?.[0]?.template_id || '');
    } catch (e) {
      setListError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setListLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const loadDetail = useCallback(
    async (templateId: string) => {
      if (!templateId) return;
      const requestId = detailRequestRef.current + 1;
      detailRequestRef.current = requestId;
      setDetailLoading(true);
      setDetailError(null);
      try {
        const data = await fetchTemplate(templateId);
        if (detailRequestRef.current !== requestId) return;
        setDetail(data.template);
        setFlow({ nodes: data.flow?.nodes ?? [], edges: data.flow?.edges ?? [] });
      } catch (e) {
        if (detailRequestRef.current !== requestId) return;
        setDetail(null);
        setDetailError(apiErrorMessage(e, t.common.httpError));
      } finally {
        if (detailRequestRef.current === requestId) setDetailLoading(false);
      }
    },
    [t.common.httpError],
  );

  useEffect(() => {
    void loadDetail(selectedId);
  }, [selectedId, loadDetail]);

  // Urutan filter mengikuti urutan katalog server (kurasi), bukan daftar lokal;
  // konstanta lokal hanya cadangan saat katalog belum termuat.
  const verticals = useMemo(() => {
    const fromData = templates.map((item) => item.vertical).filter(Boolean);
    if (fromData.length) return Array.from(new Set(fromData));
    return TEMPLATE_VERTICALS.map((row) => row.vertical);
  }, [templates]);

  const counts = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of templates) map.set(item.vertical, (map.get(item.vertical) ?? 0) + 1);
    return map;
  }, [templates]);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return templates.filter((item) => {
      if (vertical && item.vertical !== vertical) return false;
      if (!needle) return true;
      return [item.name, item.vertical, item.tagline, ...(item.industries ?? [])]
        .join(' ')
        .toLowerCase()
        .includes(needle);
    });
  }, [templates, query, vertical]);

  const labels = useMemo(() => {
    const map: Record<string, string> = {};
    for (const node of flow.nodes) map[node.node_id] = node.label;
    return map;
  }, [flow.nodes]);

  const edgesFor = useCallback(
    (nodeId: string) => flow.edges.filter((edge) => (edge.source ?? edge.source_node_id) === nodeId),
    [flow.edges],
  );

  async function applySelectedTemplate() {
    if (!detail || applying) return;
    setApplying(true);
    try {
      const result = await applyTemplate(detail.template_id);
      const warnings = result.warnings?.length ?? 0;
      void queryClient.invalidateQueries({ queryKey: qk.agentMe() });
      void queryClient.invalidateQueries({ queryKey: ['flow'] });
      toast.success(
        warnings
          ? `Template dipakai. ${warnings} catatan perlu Anda periksa.`
          : 'Template dipakai. Draf agen sudah terisi; belum diterbitkan.',
      );
      router.push('/agents/alur');
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setApplying(false);
    }
  }

  if (listLoading) {
    return (
      <div className="grid min-h-0 w-full flex-1 gap-3 lg:grid-cols-[300px_minmax(0,1fr)] xl:grid-cols-[320px_minmax(0,1fr)]" aria-busy="true">
        <div className="flex flex-col gap-2">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  if (listError) {
    return <ErrorState message={listError} onRetry={() => void load()} />;
  }

  return (
    <div className="grid min-h-0 w-full flex-1 gap-3 lg:grid-cols-[300px_minmax(0,1fr)] xl:grid-cols-[320px_minmax(0,1fr)]" data-testid="template-gallery">
      <Card className="flex min-h-0 min-w-0 flex-col">
        <CardContent className="flex min-h-0 flex-1 flex-col gap-3 p-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Cari template atau jenis bisnis"
              aria-label="Cari template"
              className="pl-8"
            />
          </div>

          <div>
            <p className="px-1 pb-1 text-xs font-medium text-muted-foreground">Jenis bisnis</p>
            <div className="flex max-h-56 flex-col gap-0.5 overflow-y-auto" role="group" aria-label="Filter jenis bisnis">
              <button
                type="button"
                onClick={() => setVertical('')}
                aria-pressed={vertical === ''}
                className="vn-row"
                data-active={vertical === '' ? 'true' : undefined}
              >
                <span className="truncate">Semua jenis</span>
                <span className="vn-row__hint tabular-nums">{templates.length}</span>
              </button>
              {verticals.map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => setVertical(item)}
                  aria-pressed={vertical === item}
                  className="vn-row"
                  data-active={vertical === item ? 'true' : undefined}
                >
                  <span className="truncate">{item}</span>
                  <span className="vn-row__hint tabular-nums">{counts.get(item) ?? 0}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="border-t border-[hsl(var(--border))] pt-2">
            <div className="flex items-center justify-between px-1 pb-1">
              <p className="text-xs font-medium text-muted-foreground">Template</p>
              <span className="text-[11px] tabular-nums text-muted-foreground">{visible.length}</span>
            </div>
            {visible.length === 0 ? (
              <EmptyState
                icon={SearchX}
                title="Tidak ada template yang cocok"
                description="Ubah kata kunci atau pilih jenis bisnis lain."
                className="border-0"
              />
            ) : (
              <div className="flex min-h-0 max-h-[52vh] flex-1 flex-col gap-1 overflow-y-auto pr-0.5 xl:max-h-none">
                {visible.map((item) => (
                  <TemplateCard
                    key={item.template_id}
                    template={item}
                    active={item.template_id === selectedId}
                    onSelect={() => {
                      if (item.template_id === selectedId) void loadDetail(item.template_id);
                      else setSelectedId(item.template_id);
                    }}
                  />
                ))}
              </div>
            )}
          </div>

          {note ? <p className="px-1 text-[11px] leading-relaxed text-muted-foreground">{note}</p> : null}
        </CardContent>
      </Card>

      <Card className="flex min-h-0 min-w-0 flex-col">
        <CardContent className="flex min-h-0 flex-1 flex-col gap-3 p-4">
          {detailLoading ? (
            <div className="flex flex-col gap-3" aria-busy="true">
              <Skeleton className="h-8 w-2/3" />
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-56 w-full" />
            </div>
          ) : detailError ? (
            <ErrorState message={detailError} onRetry={() => void loadDetail(selectedId)} />
          ) : !detail ? (
            <p className="text-sm text-muted-foreground">Pilih template di kiri untuk melihat isinya.</p>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-xs text-muted-foreground">{detail.vertical}</p>
                  <h2 className="text-lg font-semibold text-foreground">{detail.name}</h2>
                  <p className="mt-0.5 max-w-prose text-sm leading-relaxed text-muted-foreground">{detail.tagline}</p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Tampilan template">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setView('diagram')}
                    aria-pressed={view === 'diagram'}
                    className={cn(
                      'h-8 gap-1.5 rounded-[8px] shadow-none focus-visible:ring-2 active:translate-y-px',
                      view === 'diagram'
                        ? 'border-primary bg-accent text-primary hover:bg-accent'
                        : 'border-border bg-card text-muted-foreground hover:bg-muted hover:text-foreground',
                    )}
                  >
                    <Workflow className="size-3.5" aria-hidden /> Diagram alur
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setView('preview')}
                    aria-pressed={view === 'preview'}
                    className={cn(
                      'h-8 gap-1.5 rounded-[8px] shadow-none focus-visible:ring-2 active:translate-y-px',
                      view === 'preview'
                        ? 'border-primary bg-accent text-primary hover:bg-accent'
                        : 'border-border bg-card text-muted-foreground hover:bg-muted hover:text-foreground',
                    )}
                  >
                    <MessagesSquare className="size-3.5" aria-hidden /> Preview percakapan
                  </Button>
                </div>
                <span className="text-[11px] text-muted-foreground">
                  {flow.nodes.length} langkah, {detail.industries.join(', ')}
                </span>
              </div>

              <div className="min-h-0 flex-1">
                {view === 'diagram' ? (
                  <ol className="space-y-0" aria-label="Diagram alur template">
                    {flow.nodes.map((node, index) => (
                      <FlowNodeCard
                        key={node.node_id}
                        node={node}
                        index={index}
                        outgoing={edgesFor(node.node_id)}
                        labels={labels}
                      />
                    ))}
                    {flow.nodes.length === 0 ? (
                      <p className="text-sm text-muted-foreground">Diagram alur belum tersedia untuk template ini.</p>
                    ) : null}
                  </ol>
                ) : (
                  <PreviewTranscript turns={detail.preview_turns ?? []} />
                )}
              </div>

              <div className="grid gap-3 border-t border-[hsl(var(--border))] pt-3 sm:grid-cols-2">
                <div>
                  <p className="text-xs font-medium text-foreground">Ikut terisi saat template dipakai</p>
                  <ul className="mt-1 space-y-0.5 text-xs text-muted-foreground">
                    <li className="flex items-start gap-1.5"><Check className="mt-0.5 size-3 shrink-0 text-[hsl(var(--primary))]" aria-hidden /> {detail.procedures.length} SOP dan {detail.evaluation.length} pertanyaan evaluasi</li>
                    <li className="flex items-start gap-1.5"><Check className="mt-0.5 size-3 shrink-0 text-[hsl(var(--primary))]" aria-hidden /> {detail.data_fields.length} data yang ditanyakan</li>
                    <li className="flex items-start gap-1.5"><Check className="mt-0.5 size-3 shrink-0 text-[hsl(var(--primary))]" aria-hidden /> {detail.test_scenarios.length} skenario uji otomatis</li>
                  </ul>
                </div>
                <div>
                  <p className="text-xs font-medium text-foreground">Saran pengetahuan</p>
                  <ul className="mt-1 space-y-0.5 text-xs text-muted-foreground">
                    {detail.knowledge_suggestions.slice(0, 3).map((item) => (
                      <li key={item} className="line-clamp-1">• {item}</li>
                    ))}
                  </ul>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[hsl(var(--border))] pt-3">
                <p className="max-w-md text-[11px] leading-relaxed text-muted-foreground">
                  <Sparkles className="mr-1 inline size-3" aria-hidden />
                  Template hanya mengisi draf pengaturan. Agen belum menerima panggilan sampai Anda terbitkan.
                </p>
                <div className="flex items-center gap-2">
                  <Button className="disabled:cursor-not-allowed disabled:opacity-60" onClick={() => void applySelectedTemplate()} disabled={applying} aria-busy={applying || undefined}>
                    {applying ? <Loader2 className="mr-2 size-4 animate-spin motion-reduce:animate-none" /> : null}
                    Gunakan template
                  </Button>
                </div>
              </div>
            </>
          )}

          {!detailLoading && !detailError && detail ? null : (
            <div className="mt-auto flex items-center gap-2 text-[11px] text-muted-foreground">
              <RefreshCw className="size-3" aria-hidden />
              <button type="button" className="rounded-sm underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]" onClick={() => void loadDetail(selectedId)}>Muat ulang template</button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
