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
  { value: 'text', label: 'Teks', icon: Type },
  { value: 'url', label: 'Tautan', icon: LinkIcon },
  { value: 'file', label: 'Berkas', icon: FileText },
  { value: 'crawl', label: 'Rangkai situs', icon: BookOpen },
];

const KIND_LABEL: Record<string, string> = {
  file: 'Berkas',
  url: 'Tautan',
  text: 'Teks',
  crawl: 'Rangkaian situs',
};

const STATUS_COPY: Record<string, { label: string; variant: StatusBadgeVariant }> = {
  siap: { label: 'Siap dipakai', variant: 'green' },
  diproses: { label: 'Sedang diproses', variant: 'blue' },
  gagal: { label: 'Gagal diproses', variant: 'red' },
};

const MAX_FILE_BYTES = 10 * 1024 * 1024;

function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null || !Number.isFinite(bytes) || bytes <= 0) return 'belum ada';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(value: string | null | undefined): string {
  if (!value) return 'belum pernah';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'belum pernah';
  return date.toLocaleDateString('id-ID', { day: 'numeric', month: 'short', year: 'numeric' });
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
      setFormError('Beri nama sumber supaya mudah dikenali.');
      return;
    }
    if (limitReached) {
      setFormError(`Batas ${limit} sumber untuk paket Anda sudah tercapai.`);
      return;
    }
    setBusy(true);
    try {
      if (mode === 'text') {
        if (!text.trim()) {
          setFormError('Tulis isi informasi lebih dulu.');
          setBusy(false);
          return;
        }
        const result = await addKnowledgeText(title, text);
        setDocuments(result.documents ?? []);
        toast.success('Informasi tersimpan dan sedang diproses.');
      } else if (mode === 'url') {
        if (!/^https:\/\//i.test(url.trim())) {
          setFormError('Alamat tautan harus diawali https://.');
          setBusy(false);
          return;
        }
        const result = await addKnowledgeUrl(title, url.trim());
        setDocuments(result.documents ?? []);
        toast.success('Tautan ditambahkan. Statusnya tampil di daftar.');
      } else if (mode === 'file') {
        if (!file) {
          setFormError('Pilih berkas lebih dulu.');
          setBusy(false);
          return;
        }
        if (file.size > MAX_FILE_BYTES) {
          setFormError('Ukuran berkas maksimal 10 MB.');
          setBusy(false);
          return;
        }
        const result = await addKnowledgeFile(file, title);
        setDocuments(result.documents ?? []);
        toast.success('Berkas diunggah dan sedang diproses.');
      } else {
        if (!/^https:\/\//i.test(url.trim())) {
          setFormError('Alamat situs harus diawali https://.');
          setBusy(false);
          return;
        }
        const result = await crawlKnowledgeUrl(url.trim(), title);
        setDocuments(result.documents ?? []);
        toast.success('Situs sedang dirangkai. Sumber muncul di daftar.');
      }
      resetForm();
      void load();
    } catch (e) {
      const status = (e as { status?: number } | null)?.status;
      setFormError(
        status === 403
          ? 'Merangkai situs tersedia di paket Pro dan Bisnis.'
          : status === 422
            ? 'Sumber belum bisa ditambahkan. Periksa nama, alamat, atau ukuran berkas.'
            : apiErrorMessage(e, t.common.httpError),
      );
    } finally {
      setBusy(false);
    }
  }

  async function remove(document: KnowledgeDocument) {
    if (busyId) return;
    if (!window.confirm(`Hapus sumber "${document.name}"? Agen tidak akan memakai informasinya lagi.`)) return;
    setBusyId(document.document_id);
    try {
      const result = await deleteKnowledgeDocument(document.document_id);
      setDocuments(result.documents ?? []);
      toast.success('Sumber dihapus.');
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
      toast.success('Sumber diminta diperbarui.');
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
        title="Pengetahuan"
        description="Sumber informasi yang dipakai agen untuk menjawab. Isi dokumen tidak disimpan di VoiceNow."
        actions={
          <Button variant="outline" size="sm" onClick={() => void load()}>
            <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Muat ulang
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
                  {limit == null ? ' sumber, tanpa batas angka' : ` dari ${limit} sumber`}
                  {usedCount ? `, ${usedCount} tercatat di layanan suara` : ''}
                </p>
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                  <span className="vn-chip">Ukuran {formatBytes(sizes?.used_bytes)}</span>
                  <span className="vn-chip">
                    {sizes?.indexed === true ? 'Sudah bisa dipakai' : sizes?.indexed === false ? 'Sedang diproses' : 'Status ukuran belum tersedia'}
                  </span>
                </div>
              </div>
              {limit != null ? <Progress ariaLabel="Pemakaian sumber pengetahuan" value={usagePct} /> : null}
              {limitReached ? (
                <p className="text-[11px] leading-relaxed text-muted-foreground">
                  Batas sumber paket Anda tercapai. Hapus sumber lama atau{' '}
                  <Link className="underline" href="/billing">lihat paket</Link> untuk menambah.
                </p>
              ) : null}
              {note ? <p className="text-[11px] leading-relaxed text-muted-foreground">{note}</p> : null}
            </CardContent>
          </Card>

          <Card>
            <CardContent className="flex flex-col gap-3 p-4">
              <div>
                <h2 className="text-sm font-semibold text-foreground">Tambah sumber</h2>
                <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                  Pilih satu cara. Setelah ditambahkan, agen memakai informasi ini pada panggilan berikutnya setelah diterbitkan.
                </p>
              </div>

              <div className="flex flex-wrap gap-1.5" role="group" aria-label="Cara menambah sumber">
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
                    <Lock className="size-4" aria-hidden /> Rangkai situs tersedia di paket Pro dan Bisnis
                  </p>
                  <p className="text-xs leading-relaxed text-muted-foreground">
                    Paket Anda bisa memakai teks, satu tautan, dan berkas. Halaman Tagihan menjelaskan paket yang memuat rangkai situs.
                  </p>
                  <Button variant="outline" size="sm" asChild><Link href="/billing">Lihat paket</Link></Button>
                </div>
              ) : (
                <div className="grid gap-3">
                  <div className="space-y-1.5">
                    <Label htmlFor="kb-name">{mode === 'file' ? 'Nama sumber (opsional)' : 'Nama sumber'}</Label>
                    <Input
                      id="kb-name"
                      value={name}
                      maxLength={80}
                      placeholder="Contoh: Jam layanan dan harga"
                      onChange={(event) => setName(event.target.value)}
                    />
                  </div>

                  {mode === 'text' ? (
                    <div className="space-y-1.5">
                      <Label htmlFor="kb-text">Isi informasi</Label>
                      <Textarea
                        id="kb-text"
                        rows={5}
                        value={text}
                        placeholder="Tulis informasi bisnis yang boleh dibaca agen. Jangan menulis data pribadi pelanggan."
                        onChange={(event) => setText(event.target.value)}
                      />
                      <p className="text-[11px] text-muted-foreground">Isi teks dikirim ke layanan suara dan tidak disimpan di VoiceNow.</p>
                    </div>
                  ) : null}

                  {mode === 'url' ? (
                    <div className="space-y-1.5">
                      <Label htmlFor="kb-url">Alamat halaman</Label>
                      <Input
                        id="kb-url"
                        value={url}
                        inputMode="url"
                        placeholder="https://"
                        onChange={(event) => setUrl(event.target.value)}
                      />
                      <p className="text-[11px] text-muted-foreground">Agen membaca isi halaman ini. Pastikan halaman bisa dibuka publik.</p>
                    </div>
                  ) : null}

                  {mode === 'file' ? (
                    <div className="space-y-1.5">
                      <Label htmlFor="kb-file">Berkas</Label>
                      <input
                        id="kb-file"
                        ref={fileRef}
                        type="file"
                        accept=".pdf,.txt,.md,.docx"
                        onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                        className="block w-full rounded-[10px] border border-[hsl(var(--input))] bg-card px-3 py-2 text-sm file:mr-3 file:rounded-[8px] file:border-0 file:bg-[hsl(var(--secondary))] file:px-3 file:py-1.5 file:text-xs file:font-medium"
                      />
                      <p className="text-[11px] text-muted-foreground">PDF, TXT, MD, atau DOCX hingga 10 MB.</p>
                    </div>
                  ) : null}

                  {mode === 'crawl' && !crawlLocked ? (
                    <div className="space-y-1.5">
                      <Label htmlFor="kb-crawl">Alamat situs</Label>
                      <Input
                        id="kb-crawl"
                        value={url}
                        inputMode="url"
                        placeholder="https://"
                        onChange={(event) => setUrl(event.target.value)}
                      />
                      <p className="text-[11px] text-muted-foreground">
                        Hingga 10 halaman pertama dari situs yang sama. Hasilnya muncul sebagai sumber terpisah.
                      </p>
                    </div>
                  ) : null}

                  {formError ? <p className="text-sm text-destructive" role="alert">{formError}</p> : null}

                  <div className="flex flex-wrap items-center gap-2">
                    <Button onClick={() => void submit()} loading={busy} disabled={busy || limitReached}>
                      {busy ? null : mode === 'file' ? <Upload className="mr-1.5 size-4" aria-hidden /> : <Plus className="mr-1.5 size-4" aria-hidden />}
                      {mode === 'crawl' ? 'Rangkai situs' : 'Tambah sumber'}
                    </Button>
                    <p className="text-[11px] text-muted-foreground">Bisa memakan beberapa saat sampai status menjadi “siap”.</p>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardContent className="flex flex-col gap-3 p-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-sm font-semibold text-foreground">Sumber tersimpan</h2>
                <span className="text-[11px] text-muted-foreground">{documents.length} sumber</span>
              </div>

              {documents.length === 0 ? (
                <EmptyState
                  icon={BookOpen}
                  title="Belum ada sumber"
                  description="Tambahkan jam layanan, daftar harga, atau cara pemesanan agar agen bisa menjawab."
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
                            <span>{KIND_LABEL[document.kind] ?? 'Sumber'}</span>
                            <span>{formatBytes(document.size_bytes)}</span>
                            <span>Diperbarui {formatDate(document.synced_at)}</span>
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
                            aria-label={`Sinkron ulang ${document.name}`}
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
                            aria-label={`Hapus ${document.name}`}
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
                VoiceNow hanya menyimpan nama, jenis, status, dan ukuran sumber. Isi dokumen tetap berada di layanan suara
                dan dihapus mengikuti janji privasi pada halaman Pagar pengaman.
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
  return value > 0 ? `${value} sumber` : '';
}
