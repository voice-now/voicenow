'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { useQueryClient } from '@tanstack/react-query';
import { Check, Loader2, Lock, RefreshCw, ShieldAlert } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import {
  fetchTenantTools,
  fetchToolsCatalog,
  saveTenantTools,
  saveWebhookSecret,
  validateWebhookUrl,
} from '@/lib/elevenagents-api';
import type { TenantTool, ToolCatalogItem } from '@/lib/elevenagents-api';
import { ACCESS_KEY_HELP, MANAGED_TOOL_COPY, planLabel } from '@/lib/agent-features';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';
import { qk } from '@/lib/queries';

/**
 * Aksi & integrasi (fitur 8).
 *
 * Kartu aksi terkelola dengan badge paket; konektor CRM & webhook hanya untuk
 * Bisnis dan memakai form yang jelas: nama, alamat tujuan HTTPS, periksa alamat,
 * lalu kunci akses. Kunci akses dikirim sekali saat simpan, tidak pernah
 * ditampilkan kembali, dan tidak disimpan di state setelah berhasil.
 */

const PLAN_RANK: Record<string, number> = { starter: 1, trial: 1, pro: 2, business: 3 };

const ORDER = ['handoff', 'note', 'booking', 'notify', 'webhook'];

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';

function rank(plan: string | null | undefined): number {
  return PLAN_RANK[plan ?? 'starter'] ?? 1;
}

function planBadge(plan: string | null | undefined): string {
  if (!plan || plan === 'starter' || plan === 'trial') return 'Semua paket';
  return `Paket ${planLabel(plan)}`;
}

function defaultTool(kind: string): TenantTool {
  return {
    kind,
    enabled: false,
    label: MANAGED_TOOL_COPY[kind]?.label ?? kind,
    webhook_url: '',
    webhook_name: '',
    notify_channel: 'whatsapp',
    notify_target: '',
  };
}

function mergeTools(catalog: ToolCatalogItem[], saved: TenantTool[]): TenantTool[] {
  const savedByKind = new Map(saved.map((tool) => [tool.kind, tool]));
  const kinds = catalog.length ? catalog.map((item) => item.kind) : ORDER;
  return kinds
    .filter((kind) => kind in MANAGED_TOOL_COPY)
    .map((kind) => ({ ...defaultTool(kind), ...(savedByKind.get(kind) ?? {}) }));
}

export function GuidedToolsPanel() {
  const { t } = useT();
  const queryClient = useQueryClient();
  const [catalog, setCatalog] = useState<ToolCatalogItem[]>([]);
  const [planCode, setPlanCode] = useState<string>('starter');
  const [original, setOriginal] = useState<TenantTool[] | null>(null);
  const [tools, setTools] = useState<TenantTool[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  const [webhookName, setWebhookName] = useState('');
  const [webhookUrl, setWebhookUrl] = useState('');
  const [accessKey, setAccessKey] = useState('');
  const [checking, setChecking] = useState(false);
  const [urlState, setUrlState] = useState<'idle' | 'ok' | 'error'>('idle');
  const [urlMessage, setUrlMessage] = useState('');
  const [savingWebhook, setSavingWebhook] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [catalogData, tenantData] = await Promise.all([fetchToolsCatalog(), fetchTenantTools()]);
      const merged = mergeTools(catalogData.tools ?? [], tenantData.tools ?? []);
      setCatalog(catalogData.tools ?? []);
      setPlanCode(catalogData.plan_code ?? 'starter');
      setTools(merged);
      setOriginal(JSON.parse(JSON.stringify(merged)) as TenantTool[]);
      const webhook = merged.find((tool) => tool.kind === 'webhook');
      setWebhookName(webhook?.webhook_name ?? '');
      setWebhookUrl(webhook?.webhook_url ?? '');
      setAccessKey('');
      setUrlState('idle');
      setUrlMessage('');
    } catch (e) {
      setError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const dirty = useMemo(
    () => !!tools && !!original && JSON.stringify(tools) !== JSON.stringify(original),
    [tools, original],
  );

  useEffect(() => {
    if (!dirty) return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [dirty]);

  const catalogByKind = useMemo(() => {
    const map = new Map<string, ToolCatalogItem>();
    for (const item of catalog) map.set(item.kind, item);
    return map;
  }, [catalog]);

  function patch(kind: string, updater: (tool: TenantTool) => void) {
    setTools((current) => {
      if (!current) return current;
      const next = JSON.parse(JSON.stringify(current)) as TenantTool[];
      const tool = next.find((item) => item.kind === kind);
      if (tool) updater(tool);
      return next;
    });
  }

  function entitled(item: ToolCatalogItem | undefined, kind: string): boolean {
    if (item) return item.available !== false;
    const required = MANAGED_TOOL_COPY[kind]?.requires_plan ?? 'starter';
    return rank(planCode) >= rank(required);
  }

  async function checkUrl() {
    if (checking) return;
    const url = webhookUrl.trim();
    setUrlState('idle');
    setUrlMessage('');
    if (!url) {
      setUrlState('error');
      setUrlMessage('Isi alamat tujuan lebih dulu.');
      return;
    }
    if (!/^https:\/\//i.test(url)) {
      setUrlState('error');
      setUrlMessage('Alamat harus diawali https:// agar data aman.');
      return;
    }
    setChecking(true);
    try {
      const result = await validateWebhookUrl(url);
      if (result.valid) {
        setWebhookUrl(result.normalized || url);
        setUrlState('ok');
        setUrlMessage('Alamat aman dipakai.');
      } else {
        setUrlState('error');
        setUrlMessage('Alamat belum bisa dipakai. Periksa kembali.');
      }
    } catch (e) {
      setUrlState('error');
      const status = (e as { status?: number } | null)?.status;
      setUrlMessage(
        status === 422
          ? 'Alamat harus HTTPS dan tidak boleh mengarah ke jaringan internal.'
          : apiErrorMessage(e, t.common.httpError),
      );
    } finally {
      setChecking(false);
    }
  }

  async function save() {
    if (!tools || saving) return;
    setSaving(true);
    try {
      const result = await saveTenantTools(tools);
      const saved = mergeTools(catalog, result.tools ?? tools);
      setTools(saved);
      setOriginal(JSON.parse(JSON.stringify(saved)) as TenantTool[]);
      setSavedAt(new Date().toISOString());
      void queryClient.invalidateQueries({ queryKey: qk.agentMe() });
      toast.success('Aksi tersimpan.');
      if (result.warnings?.length) toast.message(result.warnings[0]);
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setSaving(false);
    }
  }

  async function saveWebhook() {
    if (savingWebhook) return;
    const url = webhookUrl.trim();
    if (!url) {
      setUrlMessage('Isi alamat tujuan lebih dulu.');
      setUrlState('error');
      return;
    }
    setSavingWebhook(true);
    try {
      if (accessKey.trim()) {
        await saveWebhookSecret({
          name: webhookName.trim() || 'Konektor CRM',
          url,
          auth_header: 'Authorization',
          secret_value: accessKey.trim(),
        });
        setAccessKey('');
      }
      const nextTools = (tools ?? []).map((tool) =>
        tool.kind === 'webhook'
          ? { ...tool, webhook_name: webhookName.trim(), webhook_url: url }
          : tool,
      );
      const result = await saveTenantTools(nextTools);
      const saved = mergeTools(catalog, result.tools ?? nextTools);
      setTools(saved);
      setOriginal(JSON.parse(JSON.stringify(saved)) as TenantTool[]);
      setSavedAt(new Date().toISOString());
      toast.success(accessKey.trim() ? 'Konektor tersimpan. Kunci akses tidak akan ditampilkan lagi.' : 'Konektor tersimpan tanpa kunci akses.');
      if (result.warnings?.length) toast.message(result.warnings[0]);
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setSavingWebhook(false);
    }
  }

  if (loading) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-32 w-full" />
      </div>
    );
  }
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;
  if (!tools) return null;

  return (
    <div className="flex flex-col gap-4" data-testid="guided-tools">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-foreground">Aksi &amp; integrasi</h2>
          <p className="mt-0.5 max-w-prose text-sm leading-relaxed text-muted-foreground">
            Apa yang boleh dilakukan agen setelah memahami kebutuhan pelanggan. Nyalakan hanya yang sudah siap ditangani tim.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="vn-chip">{savedAt ? 'Tersimpan' : dirty ? 'Belum tersimpan' : 'Sesuai tersimpan'}</span>
          <Button variant="ghost" size="sm" onClick={() => void load()}>
            <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Muat ulang
          </Button>
        </div>
      </div>

      <ul className="flex flex-col gap-2">
        {tools.map((tool) => {
          const item = catalogByKind.get(tool.kind);
          const copy = MANAGED_TOOL_COPY[tool.kind];
          const allowed = entitled(item, tool.kind);
          const label = item?.label || copy?.label || tool.kind;
          const description = item?.description || copy?.description || '';
          const required = item?.requires_plan ?? copy?.requires_plan ?? 'starter';
          return (
            <li key={tool.kind}>
              <Card>
                <CardContent className="flex flex-col gap-2 p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-foreground">
                        {label}
                        <span className="vn-chip">{tool.kind === 'booking' && allowed ? 'Akses aktif' : planBadge(required)}</span>
                        {!allowed ? <Lock className="size-3.5 text-muted-foreground" aria-hidden /> : null}
                      </p>
                      <p className="mt-0.5 max-w-prose text-xs leading-relaxed text-muted-foreground">{description}</p>
                    </div>
                    <Switch
                      checked={tool.enabled}
                      disabled={!allowed && !(tool.kind === 'booking' && tool.enabled)}
                      aria-label={label}
                      onCheckedChange={(checked) => patch(tool.kind, (next) => { next.enabled = checked; })}
                    />
                  </div>

                  {!allowed ? (
                    <p className="text-[11px] leading-relaxed text-muted-foreground">
                      {tool.kind === 'booking'
                        ? 'Perlu paket Pro atau Bisnis, trial aktif, atau hak Booking yang tercatat.'
                        : `Tersedia di paket ${planLabel(required)}.`}{' '}
                      <Link className="underline" href="/billing">Lihat paket</Link>
                    </p>
                  ) : null}

                  {allowed && tool.enabled && tool.kind === 'notify' ? (
                    <div className="grid gap-2 border-t border-[hsl(var(--border))] pt-2 sm:grid-cols-[160px_minmax(0,1fr)]">
                      <div className="space-y-1">
                        <Label htmlFor="notify-channel">Kirim lewat</Label>
                        <select
                          id="notify-channel"
                          className="vn-select w-full"
                          value={tool.notify_channel ?? 'whatsapp'}
                          onChange={(event) => patch(tool.kind, (next) => { next.notify_channel = event.target.value; })}
                        >
                          <option value="whatsapp">WhatsApp</option>
                          <option value="email">Email</option>
                        </select>
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="notify-target">
                          {tool.notify_channel === 'email' ? 'Alamat email staf' : 'Nomor WhatsApp staf'}
                        </Label>
                        <Input
                          id="notify-target"
                          value={tool.notify_target ?? ''}
                          inputMode={tool.notify_channel === 'email' ? 'email' : 'tel'}
                          placeholder={tool.notify_channel === 'email' ? 'nama@bisnis.com' : '08…'}
                          onChange={(event) => patch(tool.kind, (next) => { next.notify_target = event.target.value; })}
                        />
                      </div>
                    </div>
                  ) : null}

                  {allowed && tool.enabled && tool.kind === 'booking' ? (
                    <p className="text-[11px] leading-relaxed text-muted-foreground">
                      Simpan aksi, lalu klik Terbitkan perubahan agar agen dapat memeriksa jadwal dan membuat reservasi.
                      Selesaikan pengaturan Buku Reservasi sebelum menerima booking dari agen.
                    </p>
                  ) : null}
                </CardContent>
              </Card>
            </li>
          );
        })}
      </ul>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-foreground">Konektor CRM &amp; webhook</h3>
              <p className="mt-0.5 max-w-prose text-xs leading-relaxed text-muted-foreground">
                Kirim ringkasan percakapan ke sistem bisnis Anda setelah panggilan selesai.
              </p>
            </div>
            <span className="vn-chip">{planBadge('business')}</span>
          </div>

          {rank(planCode) < rank('business') ? (
            <div className="flex flex-col items-start gap-2 rounded-[10px] border border-dashed border-[hsl(var(--border))] p-3">
              <p className="inline-flex items-center gap-2 text-sm font-medium text-foreground">
                <Lock className="size-4" aria-hidden /> Konektor tersedia di paket Bisnis
              </p>
              <p className="text-xs leading-relaxed text-muted-foreground">
                Paket {planLabel(planCode)} belum mencakup pengiriman data ke sistem lain. Semua aksi lain tetap bisa dipakai.
              </p>
              <Button variant="outline" size="sm" asChild><Link className="rounded-sm underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]" href="/billing">Lihat paket</Link></Button>
            </div>
          ) : (
            <div className="grid gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="webhook-name">Nama konektor</Label>
                <Input
                  id="webhook-name"
                  value={webhookName}
                  placeholder="Contoh: CRM penjualan"
                  onChange={(event) => setWebhookName(event.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="webhook-url">Alamat tujuan</Label>
                <div className="flex flex-wrap gap-2">
                  <Input
                    id="webhook-url"
                    value={webhookUrl}
                    placeholder="https://"
                    inputMode="url"
                    className="min-w-0 flex-1"
                    onChange={(event) => { setWebhookUrl(event.target.value); setUrlState('idle'); setUrlMessage(''); }}
                  />
                  <Button variant="outline" onClick={() => void checkUrl()} loading={checking}>
                    {checking ? null : <ShieldAlert className="mr-1.5 size-4" aria-hidden />} Periksa alamat
                  </Button>
                </div>
                {urlMessage ? (
                  <p className={cn('inline-flex items-start gap-1.5 text-[11px]', urlState === 'ok' ? 'text-[hsl(var(--primary))]' : 'text-destructive')}>
                    {urlState === 'ok' ? <Check className="mt-0.5 size-3 shrink-0" aria-hidden /> : null}
                    {urlMessage}
                  </p>
                ) : (
                  <p className="text-[11px] leading-relaxed text-muted-foreground">
                    Harus diawali https://. Alamat internal jaringan kantor tidak bisa dipakai.
                  </p>
                )}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="webhook-key">Kunci akses</Label>
                <Input
                  id="webhook-key"
                  type="password"
                  autoComplete="new-password"
                  value={accessKey}
                  placeholder="Opsional, sesuai sistem tujuan"
                  onChange={(event) => setAccessKey(event.target.value)}
                />
                <p className="text-[11px] leading-relaxed text-muted-foreground">{ACCESS_KEY_HELP}</p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button onClick={() => void saveWebhook()} loading={savingWebhook} disabled={savingWebhook || !webhookUrl.trim()}>
                  {savingWebhook ? null : <Loader2 className="mr-1.5 size-4 animate-spin motion-reduce:animate-none" aria-hidden />} Simpan konektor
                </Button>
                <p className="text-[11px] text-muted-foreground">Data dikirim hanya setelah panggilan selesai.</p>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-[hsl(var(--border))] bg-card px-3 py-2.5">
        <div className="min-w-0">
          <p className="text-xs text-muted-foreground">
            {dirty ? 'Ada perubahan aksi yang belum disimpan.' : savedAt ? 'Aksi tersimpan.' : 'Belum ada perubahan.'}
          </p>
          <p className="text-[11px] text-muted-foreground">
            Terbitkan dari halaman <Link className="underline" href="/agents/alur">Alur &amp; SOP</Link> setelah meninjau.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => { setTools(original ? (JSON.parse(JSON.stringify(original)) as TenantTool[]) : null); setSavedAt(null); }}
            disabled={!dirty || saving}
          >
            Buang perubahan
          </Button>
          <Button size="sm" onClick={() => void save()} disabled={!dirty || saving} loading={saving}>
            {saving ? null : <Loader2 className="mr-1.5 size-3.5 animate-spin motion-reduce:animate-none" aria-hidden />} Simpan aksi
          </Button>
        </div>
      </div>
    </div>
  );
}
