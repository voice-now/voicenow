'use client';
import { useState, type FormEvent, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BookOpen, FileText, Link as LinkIcon, Plus, Search, Trash2, Type, Upload, type LucideIcon } from 'lucide-react';
import { toast } from 'sonner';
import { StatusBadge, type StatusBadgeVariant } from '@/components/vn/status-badge';
import { PageHeader } from '@/components/layout/page-header';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Textarea } from '@/components/ui/textarea';
import { ApiError, deleteDocument, listDocuments, testRetrieval, uploadDocuments, type RagDoc } from '@/lib/api';
import { qk, useBusinessSettings, usePatchBusinessSettings, useQuota } from '@/lib/queries';
import { planKbLimit } from '@/lib/d24';
import { cn } from '@/lib/utils';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import { apiErrorDetail, apiErrorMessage } from '@/lib/i18n/errors';

type Kind = 'file' | 'url' | 'paste';
type Status = 'processing' | 'ready' | 'failed';

const KINDS: Kind[] = ['file', 'url', 'paste'];
const KIND_ICON: Record<Kind, LucideIcon> = { file: FileText, url: LinkIcon, paste: Type };
const STATUS_VARIANT: Record<Status, StatusBadgeVariant> = { processing: 'blue', ready: 'green', failed: 'red' };
const MAX_BYTES = 10 * 1024 * 1024; // = MAX_RAG_UPLOAD_BYTES backend
// Portal Radix keluar dari .vn-console; pasang ulang token console (teal + Instrument Sans) di dalam dialog.
const DIALOG_CLS = 'vn-console !bg-card sm:max-w-[520px]';

function DocRow({ kind, name, meta, status, label, hint, children }: {
  kind: string; name: string; meta: string; status: Status; label: string; hint?: string; children: ReactNode;
}) {
  const Icon = KIND_ICON[kind as Kind] ?? FileText;
  return (
    <li className="flex items-center gap-3 px-5 py-3.5 xl:px-6">
      <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-[10px] bg-accent text-primary">
        <Icon className="size-[18px]" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col items-start gap-1 sm:flex-row sm:items-center sm:gap-3">
        <div className="min-w-0 flex-1 self-stretch">
          <p className="truncate text-sm font-semibold">{name}</p>
          <p className="truncate text-xs text-muted-foreground">{meta}</p>
          {hint ? <p className="text-xs text-destructive">{hint}</p> : null}
        </div>
        <StatusBadge variant={STATUS_VARIANT[status]}>{label}</StatusBadge>
      </div>
      {children}
    </li>
  );
}

/** Potongan dokumen diawali "Judul — Bagian" lalu baris kosong (chunk_document backend). */
function Snippet({ body }: { body: string }) {
  const [head, ...rest] = (body || '').split('\n\n');
  const text = rest.length ? rest.join('\n\n') : head;
  return (
    <div className="space-y-1 rounded-lg border bg-secondary/40 p-3">
      {rest.length ? <p className="truncate text-xs font-semibold text-muted-foreground">{head}</p> : null}
      <p className="whitespace-pre-line break-words text-sm">{text.length > 280 ? `${text.slice(0, 280)}…` : text}</p>
    </div>
  );
}

export default function KnowledgePage() {
  const { t } = useT();
  const k = t.knowledge;
  const http = t.common.httpError;
  const fmt = useFmt();
  const qc = useQueryClient();
  const refresh = () => {
    qc.invalidateQueries({ queryKey: qk.knowledge() });
    // Dokumen adalah sumber sinyal "pengetahuan" di dashboard/SetupGuide.
    // Tanpa invalidasi ini, /api/agents/me tetap memakai cache draft lama
    // sehingga checklist masih "Lengkapi pengetahuan" setelah upload.
    qc.invalidateQueries({ queryKey: qk.agentMe() });
  };

  const list = useQuery({ queryKey: qk.knowledge(), queryFn: listDocuments });
  const docs = list.data?.documents ?? [];
  const hasDocs = docs.length > 0;
  // D-24 — batas knowledge base mengikuti paket (Starter 5 · Pro 20 · Bisnis lanjutan).
  const { data: quota } = useQuota();
  const kbLimit = planKbLimit(quota?.plan_code);
  const kbLimitReached = kbLimit != null && docs.length >= kbLimit;
  const settingsQ = useBusinessSettings();
  const patchSettings = usePatchBusinessSettings();
  const [hoursDraft, setHoursDraft] = useState<string | null>(null);
  const [servicesDraft, setServicesDraft] = useState<string | null>(null);
  const savedHours = settingsQ.data?.business_hours ?? '';
  const savedServices = (settingsQ.data?.services ?? []).join(', ');
  const hoursValue = hoursDraft ?? savedHours;
  const servicesValue = servicesDraft ?? savedServices;
  const knowledgeDirty = hoursDraft !== null || servicesDraft !== null;

  function saveHoursAndServices() {
    patchSettings.mutate({
      business_hours: hoursValue.trim(),
      services: servicesValue.split(',').map((item) => item.trim()).filter(Boolean),
    }, {
      onSuccess: () => {
        setHoursDraft(null);
        setServicesDraft(null);
        toast.success(k.hours.saved);
        qc.invalidateQueries({ queryKey: qk.agentMe() });
      },
      onError: () => toast.error(k.hours.error),
    });
  }

  // --- Tambah dokumen ---
  const [addOpen, setAddOpen] = useState(false);
  const [kind, setKind] = useState<Kind>('file');
  const [title, setTitle] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState('');
  const [paste, setPaste] = useState('');
  const [formError, setFormError] = useState('');
  const [dragOver, setDragOver] = useState(false);

  // Detail backend hanya untuk memilih kalimat; teks mentahnya tidak pernah tampil.
  const uploadError = (e: unknown, kind: Kind) => {
    const detail = apiErrorDetail(e);
    if (detail.includes('kb_unreadable')) return k.add.errUnreadable;
    if (detail.includes('rag_write_unknown') || detail.includes('rag_document_incomplete')) return k.add.errUncertain;
    if (e instanceof ApiError && e.status === 400) {
      if (kind === 'url') return k.add.errUrl;
      if (kind === 'file') return detail.includes('blocked') || detail.includes('unsupported') ? k.add.errType : k.add.errUnreadable;
    }
    return apiErrorMessage(e, http);
  };

  const upload = useMutation({
    mutationFn: (v: { form: FormData; kind: Kind; name: string }) => uploadDocuments(v.form),
    onSuccess: (res) => {
      if (res.status === 'FAILED') { toast.error(k.add.errUnreadable); return; }
      toast.success(k.add.done.replace('{title}', () => res.title || k.docs.untitled));
      setAddOpen(false);
      setTitle(''); setFile(null); setUrl(''); setPaste('');
    },
    onError: (e, v) => { toast.error(uploadError(e, v.kind)); },
    // Ditunggu: baris "Diproses" bertahan sampai daftar baru tiba (tanpa kedip).
    onSettled: refresh,
  });
  const pending = upload.isPending ? upload.variables : undefined;

  const pickFile = (f?: File) => {
    if (!f || upload.isPending) return;
    setFile(f);
    setFormError(f.size > MAX_BYTES ? k.add.errTooLarge : '');
  };

  const submitAdd = (e: FormEvent) => {
    e.preventDefault();
    const form = new FormData();
    let name = title.trim();
    if (name) form.append('title', name);
    if (kind === 'file') {
      if (!file?.size) return setFormError(k.add.needFile);
      if (file.size > MAX_BYTES) return setFormError(k.add.errTooLarge);
      form.append('file', file);
      name ||= file.name;
    } else if (kind === 'url') {
      if (!/^https?:\/\/\S+/i.test(url.trim())) return setFormError(k.add.needUrl);
      form.append('url', url.trim());
      name ||= url.trim();
    } else {
      if (!paste.trim()) return setFormError(k.add.needText);
      form.append('paste', paste);
      name ||= paste.trim().slice(0, 60); // judul default backend
    }
    setFormError('');
    upload.mutate({ form, kind, name });
  };

  // --- Coba tanya ---
  const [question, setQuestion] = useState('');
  const ask = useMutation({ mutationFn: (query: string) => testRetrieval({ query, match_count: 3 }) });

  // --- Hapus --- (open terpisah dari dokumen agar judul tidak berkedip saat animasi tutup)
  const [toDelete, setToDelete] = useState<RagDoc | null>(null);
  const [delOpen, setDelOpen] = useState(false);
  const remove = useMutation({
    mutationFn: (id: string) => deleteDocument(id),
    onSuccess: () => { toast.success(k.del.done); setDelOpen(false); ask.reset(); },
    onError: (e) => { toast.error(apiErrorMessage(e, http)); },
    onSettled: refresh,
  });

  return (
    <div className="min-w-0 space-y-4 xl:space-y-5">
      {/* OPS-06b: judul halaman 24/600 + sub 14 (token .vn-page-title 24/550). */}
      <PageHeader
        title={k.title}
        description={k.subtitle}
        actions={<Button className="min-h-11" onClick={() => { setFormError(''); setAddOpen(true); }}><Plus aria-hidden />{k.add.cta}</Button>}
      />

      <Card className="shadow-none">
        <CardContent className="space-y-4 p-5 xl:p-6">
          <div>
            <h2 className="text-[17px] font-semibold">{k.hours.title}</h2>
            <p className="mt-1 text-sm text-muted-foreground">{k.hours.hint}</p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="kb-hours">{k.hours.label}</Label>
              <Input id="kb-hours" value={hoursValue} placeholder={k.hours.placeholder} onChange={(event) => setHoursDraft(event.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="kb-services">{k.hours.servicesLabel}</Label>
              <Input id="kb-services" value={servicesValue} placeholder={k.hours.servicesPlaceholder} onChange={(event) => setServicesDraft(event.target.value)} />
              <p className="text-xs text-muted-foreground">{k.hours.servicesHint}</p>
            </div>
          </div>
          <Button onClick={saveHoursAndServices} disabled={!knowledgeDirty || patchSettings.isPending}>
            {patchSettings.isPending ? k.hours.saving : k.hours.save}
          </Button>
        </CardContent>
      </Card>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_270px] xl:grid-cols-[minmax(0,1fr)_300px] xl:gap-5">
        <Card className="min-w-0 shadow-none">
          <CardContent className="p-0">
            <div className="px-5 pb-3 pt-5 xl:px-6 xl:pt-6">
              <h2 className="text-[17px] font-semibold">{k.docs.title}{list.data ? ` (${docs.length})` : ''}</h2>
              {list.data ? (
                <p className="mt-1 text-xs text-muted-foreground" data-testid="kb-limit">
                  {kbLimit != null
                    ? k.docs.limit.replace('{used}', String(docs.length)).replace('{limit}', String(kbLimit))
                    : k.docs.limitAdvanced.replace('{used}', String(docs.length))}
                </p>
              ) : null}
              {kbLimitReached ? (
                <p role="status" data-testid="kb-limit-reached" className="mt-1 text-xs text-warning">{k.docs.limitReached}</p>
              ) : null}
            </div>
            {list.data ? (
              !hasDocs && !pending ? (
                <div className="mx-5 mb-5 flex items-start gap-3 rounded-lg border border-dashed p-4 xl:mx-6">
                  <BookOpen className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden />
                  <div>
                    <p className="text-sm font-semibold">{k.docs.emptyTitle}</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">{k.docs.emptyBody}</p>
                  </div>
                </div>
              ) : (
                <ul className="divide-y divide-border border-t">
                  {pending ? (
                    <DocRow kind={pending.kind} name={pending.name} meta={k.source[pending.kind]} status="processing" label={k.status.processing}>
                      <span aria-hidden className="size-11 shrink-0" />
                    </DocRow>
                  ) : null}
                  {docs.map((d) => {
                    const name = d.title || k.docs.untitled;
                    // ponytail: daftar tidak punya kolom status; jumlah potongan teks = satu-satunya bukti server.
                    // Upload sinkron, jadi "Diproses" hanya ada selama request di tab ini (baris pending di atas).
                    const status: Status = (d.chunk_count ?? 0) > 0 ? 'ready' : 'failed';
                    return (
                      <DocRow
                        key={d.id}
                        kind={d.source_type}
                        name={name}
                        meta={`${k.source[d.source_type as Kind] ?? k.source.file}, ${fmt.date(d.created_at)}`}
                        status={status}
                        label={k.status[status]}
                        hint={status === 'failed' ? k.docs.failedHint : undefined}
                      >
                        <Button
                          variant="ghost"
                          size="icon"
                          className="size-11 shrink-0 text-muted-foreground hover:text-destructive"
                          aria-label={k.docs.deleteLabel.replace('{title}', () => name)}
                          onClick={() => { setToDelete(d); setDelOpen(true); }}
                        >
                          <Trash2 aria-hidden />
                        </Button>
                      </DocRow>
                    );
                  })}
                </ul>
              )
            ) : list.isError ? (
              <div className="px-5 pb-5 xl:px-6">
                <ErrorState message={apiErrorMessage(list.error, http)} onRetry={() => list.refetch()} />
              </div>
            ) : (
              <div className="space-y-2 px-5 pb-5 xl:px-6"><Skeleton className="h-12 w-full" /><Skeleton className="h-12 w-full" /></div>
            )}
          </CardContent>
        </Card>

        <aside className="min-w-0" aria-labelledby="kb-ask-title">
          <Card className="shadow-none">
            <CardContent className="space-y-3 p-5 xl:p-6">
              <div>
                <h2 id="kb-ask-title" className="text-[17px] font-semibold">{k.ask.title}</h2>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{k.ask.desc}</p>
              </div>
              <form
                className="space-y-2"
                onSubmit={(e) => { e.preventDefault(); const q = question.trim(); if (q) ask.mutate(q); }}
              >
                <Label htmlFor="kb-ask">{k.ask.label}</Label>
                <Input id="kb-ask" className="h-11" maxLength={300} value={question} placeholder={k.ask.placeholder} onChange={(e) => setQuestion(e.target.value)} />
                <Button type="submit" variant="outline" className="min-h-11 w-full" loading={ask.isPending} disabled={!hasDocs || !question.trim()}>
                  <Search aria-hidden />{k.ask.submit}
                </Button>
              </form>
              <div aria-live="polite" className="space-y-2">
                {list.data && !hasDocs ? (
                  <p className="text-xs text-muted-foreground">{k.ask.needDocs}</p>
                ) : ask.isError ? (
                  <p className="text-sm text-destructive">{apiErrorMessage(ask.error, http)}</p>
                ) : ask.data ? (
                  ask.data.results.length === 0 ? (
                    <p className="text-sm text-muted-foreground">{k.ask.none}</p>
                  ) : (
                    <>
                      <p className="text-xs font-medium text-muted-foreground">{k.ask.found}</p>
                      {ask.data.results.map((r, i) => <Snippet key={r.id || i} body={r.body} />)}
                    </>
                  )
                ) : null}
              </div>
            </CardContent>
          </Card>
        </aside>
      </div>

      <Dialog open={addOpen} onOpenChange={setAddOpen}>
        <DialogContent className={DIALOG_CLS}>
          <DialogHeader>
            <DialogTitle>{k.add.title}</DialogTitle>
            <DialogDescription>{k.add.desc}</DialogDescription>
          </DialogHeader>
          <form noValidate onSubmit={submitAdd} className="min-w-0 space-y-4">
            <fieldset disabled={upload.isPending} className="min-w-0 space-y-4">
              <Tabs value={kind} onValueChange={(v) => { setKind(v as Kind); setFormError(''); }}>
                <TabsList aria-label={k.add.methodLabel} className="grid h-auto w-full grid-cols-3 gap-1 rounded-xl bg-secondary/60 p-1.5">
                  {KINDS.map((v) => {
                    const Icon = KIND_ICON[v];
                    return (
                      <TabsTrigger key={v} value={v} className="min-h-11 gap-1.5 rounded-lg data-[state=active]:bg-card data-[state=active]:shadow-sm">
                        <Icon className="size-4" aria-hidden />{k.source[v]}
                      </TabsTrigger>
                    );
                  })}
                </TabsList>
                <div className="mt-4 space-y-1.5">
                  <Label htmlFor="kb-title">{k.add.titleLabel}</Label>
                  <Input id="kb-title" className="h-11" maxLength={100} value={title} placeholder={k.add.titlePlaceholder} onChange={(e) => setTitle(e.target.value)} />
                </div>
                <TabsContent value="file" className="mt-4">
                  <input
                    id="kb-file"
                    type="file"
                    accept=".pdf,.docx,.txt,.md,.html,.htm"
                    className="peer sr-only"
                    onChange={(e) => { pickFile(e.target.files?.[0]); e.target.value = ''; }}
                  />
                  <label
                    htmlFor="kb-file"
                    onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
                    onDragLeave={() => setDragOver(false)}
                    onDrop={(e) => { e.preventDefault(); setDragOver(false); pickFile(e.dataTransfer.files?.[0]); }}
                    className={cn(
                      'flex min-h-[120px] cursor-pointer flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed p-4 text-center peer-focus-visible:outline peer-focus-visible:outline-[3px] peer-focus-visible:outline-offset-[3px] peer-focus-visible:outline-[hsl(var(--ring))]',
                      dragOver ? 'border-primary bg-accent' : 'border-border bg-secondary/40',
                    )}
                  >
                    <Upload className="size-5 text-muted-foreground" aria-hidden />
                    <span className="break-all text-sm font-medium">{file ? file.name : k.add.fileDrop}</span>
                    <span className="text-xs text-muted-foreground">{k.add.fileHint}</span>
                  </label>
                </TabsContent>
                <TabsContent value="url" className="mt-4 space-y-1.5">
                  <Label htmlFor="kb-url">{k.add.urlLabel}</Label>
                  <Input id="kb-url" type="url" inputMode="url" className="h-11" value={url} placeholder={k.add.urlPlaceholder} onChange={(e) => setUrl(e.target.value)} />
                  <p className="text-xs text-muted-foreground">{k.add.urlHint}</p>
                </TabsContent>
                <TabsContent value="paste" className="mt-4 space-y-1.5">
                  <Label htmlFor="kb-paste">{k.add.pasteLabel}</Label>
                  <Textarea id="kb-paste" rows={6} value={paste} placeholder={k.add.pastePlaceholder} onChange={(e) => setPaste(e.target.value)} />
                </TabsContent>
              </Tabs>
              {formError ? <p role="alert" className="text-sm text-destructive">{formError}</p> : null}
            </fieldset>
            {upload.isPending ? <p role="status" className="text-xs text-muted-foreground">{k.add.processing}</p> : null}
            <DialogFooter className="gap-2 sm:space-x-0">
              <Button type="button" variant="outline" className="min-h-11" onClick={() => setAddOpen(false)}>
                {upload.isPending ? t.common.actions.close : t.common.actions.cancel}
              </Button>
              <Button type="submit" className="min-h-11" loading={upload.isPending}>{k.add.submit}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={delOpen} onOpenChange={setDelOpen}>
        <DialogContent className={DIALOG_CLS}>
          <DialogHeader>
            <DialogTitle>{k.del.title}</DialogTitle>
            <DialogDescription>{k.del.desc.replace('{title}', () => toDelete?.title || k.docs.untitled)}</DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2 sm:space-x-0">
            <Button variant="outline" className="min-h-11" onClick={() => setDelOpen(false)}>{t.common.actions.cancel}</Button>
            <Button variant="destructive" className="min-h-11" loading={remove.isPending} onClick={() => { if (toDelete) remove.mutate(toDelete.id); }}>
              {t.common.actions.delete}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
