'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import {
  BookOpen,
  FileText,
  Link as LinkIcon,
  Loader2,
  Lock,
  Plus,
  RefreshCw,
  RotateCcw,
  Trash2,
  Type,
  Upload,
} from 'lucide-react';

import { PageHeader } from '@/components/layout/page-header';
import { StatusBadge, type StatusBadgeVariant } from '@/components/vn/status-badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Progress } from '@/components/ui/progress';
import { Skeleton } from '@/components/ui/skeleton';
import { Textarea } from '@/components/ui/textarea';
import {
  addKnowledgeFile,
  addKnowledgeText,
  addKnowledgeUrl,
  crawlKnowledgeUrl,
  deleteKnowledgeDocument,
  fetchKnowledgeBase,
  fetchKnowledgeSize,
  resyncKnowledgeDocument,
} from '@/lib/elevenagents-api';
import type { KnowledgeDocument } from '@/lib/elevenagents-api';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

/**
 * Pengetahuan (fitur 11) — manajemen sumber informasi agen.
 *
 * Empat cara menambah: teks, tautan, berkas, dan rangkai situs (Pro+). Daftar
 * menampilkan status jujur (diproses/siap/gagal), ukuran, dan batas paket.
 * Isi dokumen TIDAK pernah ditampilkan atau disimpan di VoiceNow — halaman ini
 * hanya mengelola nama, jenis, dan status dari layanan suara.
 */

type Mode = 'text' | 'url' | 'file' | 'crawl';

const MODE_COPY: { value: Mode; label: string; icon: typeof Type }[] = [
  { value: 'text', label: 'Text', icon: Type },
  { value: 'url', label: 'Link', icon: LinkIcon },
  { value: 'file', label: 'File', icon: FileText },
  { value: 'crawl', label: 'Site crawl', icon: BookOpen },
];

const KIND_LABEL: Record<string, string> = {
  file: 'File',
  url: 'Link',
  text: 'Text',
  crawl: 'Site crawl',
};

const STATUS_COPY: Record<string, { label: string; variant: StatusBadgeVariant }> = {
  siap: { label: 'Ready to use', variant: 'green' },
  diproses: { label: 'Processing', variant: 'blue' },
  gagal: { label: 'Processing failed', variant: 'red' },
};

const MAX_FILE_BYTES = 10 * 1024 * 1024;

function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null || !Number.isFinite(bytes) || bytes <= 0) return 'not available';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(value: string | null | undefined): string {
  if (!value) return 'never';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'never';
  return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

function hostOf(url: string | null | undefined): string {
  if (!url) return '';
  try {
    return new URL(url).host;
  } catch {
    return '';
  }
}

export default function PengetahuanAgenPage() {
  const { t } = useT();
  const fileRef = useRef<HTMLInputElement | null>(null);

  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [limit, setLimit] = useState<number | null>(null);
  const [crawlAllowed, setCrawlAllowed] = useState(false);
  const [note, setNote] = useState('');
  const [sizes, setSizes] = useState<{ used_bytes: number | null; document_count: number | null; indexed: boolean | null; note: string } | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>('text');
  const [name, setName] = useState('');
  const [text, setText] = useState('');
  const [url, setUrl] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [formError, setFormError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchKnowledgeBase();
      setDocuments(data.documents ?? []);
      setLimit(typeof data.limit === 'number' ? data.limit : null);
      setCrawlAllowed(data.crawl_allowed === true);
      setNote(data.note ?? '');
      try {
        const size = await fetchKnowledgeSize();
        setSizes({
          used_bytes: size.used_bytes,
          document_count: size.document_count,
          indexed: size.indexed,
          note: size.note,
        });
      } catch {
        setSizes(null);
      }
    } catch (e) {
      setError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const limitReached = limit != null && documents.length >= limit;
  const crawlLocked = !crawlAllowed;

  function resetForm() {
    setName('');
    setText('');
    setUrl('');
    setFile(null);
    setFormError('');
    if (fileRef.current) fileRef.current.value = '';
  }

  async function submit() {
    if (busy) return;
    setFormError('');
    const title = name.trim();
    if (mode !== 'file' && !title) {
      setFormError('Give the source a name so it is easy to recognize.');
      return;
    }
    if (limitReached) {
      setFormError(`The limit of ${limit} sources for your plan has been reached.`);
      return;
    }
    setBusy(true);
    try {
      if (mode === 'text') {
        if (!text.trim()) {
          setFormError('Enter the information content first.');
          setBusy(false);
          return;
        }
        const result = await addKnowledgeText(title, text);
        setDocuments(result.documents ?? []);
        toast.success('Information saved and being processed.');
      } else if (mode === 'url') {
        if (!/^https:\/\//i.test(url.trim())) {
          setFormError('The link address must start with https://.');
          setBusy(false);
          return;
        }
        const result = await addKnowledgeUrl(title, url.trim());
        setDocuments(result.documents ?? []);
        toast.success('Link added. Its status is shown in the list.');
      } else if (mode === 'file') {
        if (!file) {
          setFormError('Choose a file first.');
          setBusy(false);
          return;
        }
        if (file.size > MAX_FILE_BYTES) {
          setFormError('The maximum file size is 10 MB.');
          setBusy(false);
          return;
        }
        const result = await addKnowledgeFile(file, title);
        setDocuments(result.documents ?? []);
        toast.success('File uploaded and being processed.');
      } else {
        if (!/^https:\/\//i.test(url.trim())) {
          setFormError('The site address must start with https://.');
          setBusy(false);
          return;
        }
        const result = await crawlKnowledgeUrl(url.trim(), title);
        setDocuments(result.documents ?? []);
        toast.success('The site is being crawled. The source appears in the list.');
      }
      resetForm();
      void load();
    } catch (e) {
      const status = (e as { status?: number } | null)?.status;
      setFormError(
        status === 403
          ? 'Site crawling is available on the Pro and Business plans.'
          : status === 422
            ? 'The source could not be added yet. Check the name, address, or file size.'
            : apiErrorMessage(e, t.common.httpError),
      );
    } finally {
      setBusy(false);
    }
  }

  async function remove(document: KnowledgeDocument) {
    if (busyId) return;
    if (!window.confirm(`Delete source "${document.name}"? The agent will no longer use its information.`)) return;
    setBusyId(document.document_id);
    try {
      const result = await deleteKnowledgeDocument(document.document_id);
      setDocuments(result.documents ?? []);
      toast.success('Source deleted.');
      void load();
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setBusyId(null);
    }
  }

  async function resync(document: KnowledgeDocument) {
    if (busyId) return;
    setBusyId(document.document_id);
    try {
      const result = await resyncKnowledgeDocument(document.document_id);
      setDocuments((current) => current.map((item) => (item.document_id === document.document_id ? result.document : item)));
      toast.success('Source refresh requested.');
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setBusyId(null);
    }
  }

  const usedCount = documentCountText(documents, sizes?.document_count);
  const usagePct = limit && limit > 0 ? Math.min(100, (documents.length / limit) * 100) : 0;

  return (
    <div className="flex flex-col gap-4" data-testid="knowledge-management">
      <PageHeader
        title="Knowledge"
        description="The information sources the agent uses to answer. Document contents are not stored in VoiceNow."
        actions={
          <Button variant="outline" size="sm" onClick={() => void load()}>
            <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Reload
          </Button>
        }
      />

      {loading ? (
        <div className="flex flex-col gap-3" aria-busy="true">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      ) : error ? (
        <ErrorState message={error} onRetry={() => void load()} />
      ) : (
        <>
          <Card>
            <CardContent className="flex flex-col gap-2 p-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-xs text-muted-foreground">
                  <span className="font-semibold tabular-nums text-foreground">{documents.length}</span>
                  {limit == null ? ' sources, no numeric limit' : ` of ${limit} sources`}
                  {usedCount ? `, ${usedCount} recorded in the voice service` : ''}
                </p>
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                  <span className="vn-chip">Size {formatBytes(sizes?.used_bytes)}</span>
                  <span className="vn-chip">
                    {sizes?.indexed === true ? 'Ready to use' : sizes?.indexed === false ? 'Processing' : 'Size status not available yet'}
                  </span>
                </div>
              </div>
              {limit != null ? <Progress ariaLabel="Knowledge source usage" value={usagePct} /> : null}
              {limitReached ? (
                <p className="text-[11px] leading-relaxed text-muted-foreground">
                  The source limit for your plan has been reached. Delete an old source or{' '}
                  <Link className="underline" href="/billing">view plans</Link> to add more.
                </p>
              ) : null}
              {note ? <p className="text-[11px] leading-relaxed text-muted-foreground">{note}</p> : null}
            </CardContent>
          </Card>

          <Card>
            <CardContent className="flex flex-col gap-3 p-4">
              <div>
                <h2 className="text-sm font-semibold text-foreground">Add a source</h2>
                <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                  Pick one method. Once added, the agent uses this information on the next call after it is published.
                </p>
              </div>

              <div className="flex flex-wrap gap-1.5" role="group" aria-label="Ways to add a source">
                {MODE_COPY.map((item) => {
                  const Icon = item.icon;
                  const active = mode === item.value;
                  const locked = item.value === 'crawl' && crawlLocked;
                  return (
                    <button
                      key={item.value}
                      type="button"
                      aria-pressed={active}
                      onClick={() => { setMode(item.value); setFormError(''); }}
                      className={cn(
                        'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border px-2.5 text-xs font-medium',
                        active
                          ? 'border-[hsl(var(--primary))] bg-[hsl(var(--accent))] text-[hsl(var(--accent-foreground))]'
                          : 'border-[hsl(var(--border))] text-muted-foreground hover:bg-[hsl(var(--secondary))]',
                        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2',
                      )}
                    >
                      <Icon className="size-3.5" aria-hidden /> {item.label}
                      {locked ? <Lock className="size-3" aria-hidden /> : null}
                    </button>
                  );
                })}
              </div>

              {mode === 'crawl' && crawlLocked ? (
                <div className="flex flex-col items-start gap-2 rounded-[10px] border border-dashed border-[hsl(var(--border))] p-3">
                  <p className="inline-flex items-center gap-2 text-sm font-medium text-foreground">
                    <Lock className="size-4" aria-hidden /> Site crawling is available on the Pro and Business plans
                  </p>
                  <p className="text-xs leading-relaxed text-muted-foreground">
                    Your plan supports text, a single link, and files. The Billing page explains the plans that include site crawling.
                  </p>
                  <Button variant="outline" size="sm" asChild><Link href="/billing">View plans</Link></Button>
                </div>
              ) : (
                <div className="grid gap-3">
                  <div className="space-y-1.5">
                    <Label htmlFor="kb-name">{mode === 'file' ? 'Source name (optional)' : 'Source name'}</Label>
                    <Input
                      id="kb-name"
                      value={name}
                      maxLength={80}
                      placeholder="Example: Service hours and pricing"
                      onChange={(event) => setName(event.target.value)}
                    />
                  </div>

                  {mode === 'text' ? (
                    <div className="space-y-1.5">
                      <Label htmlFor="kb-text">Information content</Label>
                      <Textarea
                        id="kb-text"
                        rows={5}
                        value={text}
                        placeholder="Write business information the agent may read. Do not write personal customer data."
                        onChange={(event) => setText(event.target.value)}
                      />
                      <p className="text-[11px] text-muted-foreground">Text content is sent to the voice service and is not stored in VoiceNow.</p>
                    </div>
                  ) : null}

                  {mode === 'url' ? (
                    <div className="space-y-1.5">
                      <Label htmlFor="kb-url">Page address</Label>
                      <Input
                        id="kb-url"
                        value={url}
                        inputMode="url"
                        placeholder="https://"
                        onChange={(event) => setUrl(event.target.value)}
                      />
                      <p className="text-[11px] text-muted-foreground">The agent reads the content of this page. Make sure the page is publicly accessible.</p>
                    </div>
                  ) : null}

                  {mode === 'file' ? (
                    <div className="space-y-1.5">
                      <Label htmlFor="kb-file">File</Label>
                      <input
                        id="kb-file"
                        ref={fileRef}
                        type="file"
                        accept=".pdf,.txt,.md,.docx"
                        onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                        className="block w-full rounded-[10px] border border-[hsl(var(--input))] bg-card px-3 py-2 text-sm file:mr-3 file:rounded-[8px] file:border-0 file:bg-[hsl(var(--secondary))] file:px-3 file:py-1.5 file:text-xs file:font-medium"
                      />
                      <p className="text-[11px] text-muted-foreground">PDF, TXT, MD, or DOCX up to 10 MB.</p>
                    </div>
                  ) : null}

                  {mode === 'crawl' && !crawlLocked ? (
                    <div className="space-y-1.5">
                      <Label htmlFor="kb-crawl">Site address</Label>
                      <Input
                        id="kb-crawl"
                        value={url}
                        inputMode="url"
                        placeholder="https://"
                        onChange={(event) => setUrl(event.target.value)}
                      />
                      <p className="text-[11px] text-muted-foreground">
                        Up to the first 10 pages from the same site. Results appear as separate sources.
                      </p>
                    </div>
                  ) : null}

                  {formError ? <p className="text-sm text-destructive" role="alert">{formError}</p> : null}

                  <div className="flex flex-wrap items-center gap-2">
                    <Button onClick={() => void submit()} loading={busy} disabled={busy || limitReached}>
                      {busy ? null : mode === 'file' ? <Upload className="mr-1.5 size-4" aria-hidden /> : <Plus className="mr-1.5 size-4" aria-hidden />}
                      {mode === 'crawl' ? 'Crawl site' : 'Add source'}
                    </Button>
                    <p className="text-[11px] text-muted-foreground">This may take a moment until the status becomes “ready”.</p>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardContent className="flex flex-col gap-3 p-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-sm font-semibold text-foreground">Saved sources</h2>
                <span className="text-[11px] text-muted-foreground">{documents.length} sources</span>
              </div>

              {documents.length === 0 ? (
                <EmptyState
                  icon={BookOpen}
                  title="No sources yet"
                  description="Add service hours, pricing, or how to order so the agent can answer."
                  className="border-0"
                />
              ) : (
                <ul className="flex flex-col divide-y divide-[hsl(var(--border))]">
                  {documents.map((document) => {
                    const status = STATUS_COPY[document.status] ?? { label: document.status, variant: 'gray' as StatusBadgeVariant };
                    const source = hostOf(document.source_url);
                    return (
                      <li key={document.document_id} className="flex flex-wrap items-start justify-between gap-3 py-3">
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm font-medium text-foreground">{document.name}</p>
                          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted-foreground">
                            <span>{KIND_LABEL[document.kind] ?? 'Source'}</span>
                            <span>{formatBytes(document.size_bytes)}</span>
                            <span>Last updated: {formatDate(document.synced_at)}</span>
                            {source ? <span className="truncate">{source}</span> : null}
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <StatusBadge variant={status.variant}>{status.label}</StatusBadge>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => void resync(document)}
                            disabled={busyId === document.document_id}
                            aria-label={`Resync ${document.name}`}
                          >
                            {busyId === document.document_id ? (
                              <Loader2 className="size-4 animate-spin motion-reduce:animate-none" aria-hidden />
                            ) : (
                              <RotateCcw className="size-4" aria-hidden />
                            )}
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => void remove(document)}
                            disabled={busyId === document.document_id}
                            aria-label={`Delete ${document.name}`}
                          >
                            <Trash2 className="size-4" aria-hidden />
                          </Button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}

              <p className="border-t border-[hsl(var(--border))] pt-2 text-[11px] leading-relaxed text-muted-foreground">
                VoiceNow only stores the name, type, status, and size of each source. Document contents stay in the voice service
                and are deleted according to the privacy promise on the Guardrails page.
              </p>
              {sizes?.note ? <p className="text-[11px] text-muted-foreground">{sizes.note}</p> : null}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}

/** `/api/agents/knowledge-base` tidak selalu mengirim jumlah; pakai hitungan daftar. */
function documentCountText(documents: KnowledgeDocument[], count: number | null | undefined): string {
  const value = typeof count === 'number' ? count : documents.length;
  return value > 0 ? `${value} sources` : '';
}
