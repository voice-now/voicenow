'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { AlertTriangle, Loader2, Plus, RefreshCw, Sparkles } from 'lucide-react';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import {
  activateAutomation,
  createAutomation,
  deactivateAutomation,
  fetchAutomationTemplates,
  fetchAutomations,
} from '@/lib/flow/api';
import type { Automation, AutomationTemplate } from '@/lib/flow/api';
import type { AutomationAudience, AutomationStatus } from '@/lib/flow/types';

/**
 * Otomasi (K18, K20, K21, D-B, D-C).
 *
 * Dua lapis perilaku: Alur agen memilih jalur, Otomasi berjalan tetap pada
 * pemicunya. Otomasi yang mengirim pesan ke pelanggan selalu mulai sebagai draf
 * dan hanya berjalan setelah pemilik menekan Aktifkan; otomasi ke tim boleh
 * aktif begitu lengkap.
 */

const STATUS_LABEL: Record<AutomationStatus, string> = {
  draft: 'Draf',
  active: 'Aktif',
  off: 'Nonaktif',
};

const AUDIENCE_LABEL: Record<AutomationAudience, string> = {
  customer: 'Ke pelanggan',
  team: 'Ke tim Anda',
  system: 'Ke sistem lain',
};

export default function OtomasiPage() {
  const { locale, t } = useT();
  const en = locale === 'en';
  const [items, setItems] = useState<Automation[]>([]);
  const [templates, setTemplates] = useState<AutomationTemplate[]>([]);
  const [categories, setCategories] = useState<{ id: string; label: string }[]>([]);
  const [category, setCategory] = useState('all');
  const [galleryOpen, setGalleryOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [list, gallery] = await Promise.all([fetchAutomations(), fetchAutomationTemplates()]);
      setItems(list.items);
      setTemplates(gallery.items);
      setCategories(gallery.categories);
    } catch (e) {
      setError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const visible = useMemo(
    () => (category === 'all' ? templates : templates.filter((tpl) => tpl.cat === category)),
    [templates, category],
  );

  const counts = useMemo(() => {
    let active = 0;
    let draftCustomer = 0;
    let totalRuns7d = 0;
    for (const item of items) {
      if (item.status === 'active') active += 1;
      if (item.status === 'draft' && item.audience === 'customer') draftCustomer += 1;
      totalRuns7d += item.runs_7d || 0;
    }
    return { active, draftCustomer, totalRuns7d };
  }, [items]);

  const toggle = async (item: Automation, next: boolean) => {
    setBusy(item.id);
    try {
      if (next) {
        await activateAutomation(item.id);
        toast.success('Otomasi aktif. Ia berjalan pada pemicunya mulai sekarang.');
      } else {
        await deactivateAutomation(item.id);
        toast.success('Otomasi nonaktif. Pengaturannya tetap tersimpan.');
      }
      await load();
    } catch (e) {
      const detail = (e as { detail?: { message?: string; errors?: string[] } })?.detail;
      const messages = detail?.errors?.length ? detail.errors : [apiErrorMessage(e, t.common.httpError)];
      toast.error(messages[0]);
    } finally {
      setBusy(null);
    }
  };

  const applyTemplate = async (template: AutomationTemplate) => {
    setBusy(template.id);
    try {
      const created = await createAutomation(template.id);
      toast.success(
        created.audience === 'customer'
          ? 'Draf otomasi dibuat. Otomasi ke pelanggan mulai sebagai draf; periksa lalu aktifkan.'
          : 'Draf otomasi dibuat. Lengkapi lalu aktifkan.',
      );
      window.location.href = `/automations/${created.id}`;
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setBusy(null);
    }
  };

  const createBlank = async () => {
    setBusy('blank');
    try {
      const created = await createAutomation('');
      window.location.href = `/automations/${created.id}`;
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setBusy(null);
    }
  };

  if (loading) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-10 w-56" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {en
          ? 'Rule-based actions triggered after calls, when requests change, or when called by the Agent flow.'
          : 'Yang selalu berjalan pada pemicunya: setelah panggilan, saat permintaan berubah, atau saat dipanggil Alur agen.'}
      </p>

      <div className="studio-split--wide grid gap-4">
        <section className="panel overflow-hidden">
          <div className="panel-head">
            <div className="panel-head__text">
              <h2 className="panel-title">{en ? 'Configured automations' : 'Daftar otomasi'}</h2>
              <p className="panel-sub">
                {en
                  ? `${items.length} saved rules`
                  : `${items.length} otomasi tersimpan`}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void load()}
                className="btn btn--sm"
              >
                <RefreshCw className="size-3.5" aria-hidden /> Muat ulang
              </button>
              <button
                type="button"
                onClick={() => setGalleryOpen((open) => !open)}
                className="btn btn--sm"
              >
                <Sparkles className="size-3.5" aria-hidden /> Pakai template
              </button>
              <button
                type="button"
                onClick={() => void createBlank()}
                disabled={busy === 'blank'}
                className="btn btn--primary btn--sm"
              >
                {busy === 'blank' ? (
                  <Loader2 className="size-3.5 animate-spin motion-reduce:animate-none" aria-hidden />
                ) : (
                  <Plus className="size-3.5" aria-hidden />
                )}
                Otomasi baru
              </button>
            </div>
          </div>

          {error ? (
            <div role="alert" className="border-b border-[hsl(var(--hairline))] bg-[hsl(var(--danger-soft))] px-4 py-3 text-sm text-[hsl(var(--danger))]">
              {error}
            </div>
          ) : null}

          {galleryOpen ? (
            <div className="border-b border-[hsl(var(--hairline))] bg-[hsl(var(--panel-alt))] p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold">Galeri template</h3>
                <button
                  type="button"
                  onClick={() => setGalleryOpen(false)}
                  className="btn btn--quiet btn--sm"
                >
                  {en ? 'Close' : 'Tutup'}
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Kategori template">
                {categories.map((cat) => (
                  <button
                    key={cat.id}
                    type="button"
                    role="tab"
                    aria-selected={category === cat.id}
                    className="vn-chip"
                    data-active={category === cat.id ? 'true' : undefined}
                    onClick={() => setCategory(cat.id)}
                  >
                    {cat.label}
                  </button>
                ))}
              </div>
              <div className="divide-y divide-[hsl(var(--hairline))] rounded-[var(--radius-sm)] border border-[hsl(var(--hairline))] bg-[hsl(var(--card))]">
                {visible.map((template) => (
                  <div key={template.id} className="p-3.5 space-y-2">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="text-sm font-semibold">{template.name}</p>
                          <span className="pill" data-tone="neutral">{AUDIENCE_LABEL[template.audience]}</span>
                        </div>
                        <p className="text-xs leading-relaxed text-muted-foreground">{template.desc}</p>
                        <p className="text-xs text-muted-foreground">{template.benefit}</p>
                      </div>
                      <button
                        type="button"
                        onClick={() => void applyTemplate(template)}
                        disabled={busy === template.id}
                        className="btn btn--primary btn--sm shrink-0"
                      >
                        {busy === template.id ? 'Menyiapkan…' : 'Pakai template'}
                      </button>
                    </div>
                    <details>
                      <summary className="cursor-pointer text-xs text-muted-foreground">Cara kerjanya</summary>
                      <ol className="mt-1.5 list-decimal space-y-1 pl-4 text-xs text-muted-foreground">
                        {template.how_it_works.map((line, index) => (
                          <li key={index}>{line}</li>
                        ))}
                      </ol>
                    </details>
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          <div className="panel-body">
            {items.length === 0 ? (
              <div className="empty-state">
                <h3 className="empty-state__title">Belum ada otomasi.</h3>
                <p className="empty-state__desc">
                  Pakai satu template untuk melihat contoh yang langsung berguna, misalnya ringkasan
                  panggilan ke email Anda. Otomasi yang mengirim pesan ke pelanggan selalu mulai sebagai
                  draf.
                </p>
                <button
                  type="button"
                  onClick={() => setGalleryOpen(true)}
                  className="btn btn--primary btn--sm"
                >
                  <Sparkles className="size-3.5" aria-hidden /> Lihat galeri template
                </button>
              </div>
            ) : (
              <div>
                {items.map((item) => {
                  const name = (item.live.name || item.draft.name || 'Otomasi tanpa nama') as string;
                  const steps = (item.live.steps || item.draft.steps || []) as unknown[];
                  const waitingCustomerReview = item.status === 'draft' && item.audience === 'customer';
                  return (
                    <div className="list-row" key={item.id}>
                      <div className="list-row__main space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="list-row__title">{name}</span>
                          <span className="pill" data-tone={item.status === 'active' ? 'success' : 'neutral'}>
                            {STATUS_LABEL[item.status]}
                          </span>
                          <span className="pill" data-tone="neutral">
                            {AUDIENCE_LABEL[item.audience]}
                          </span>
                        </div>
                        <div className="list-row__meta flex flex-wrap items-center gap-x-3 gap-y-1">
                          <span>{steps.length} langkah</span>
                          <span>{item.runs_7d} kali dalam 7 hari</span>
                          {item.dirty ? <span>ada perubahan belum diterbitkan</span> : null}
                          {waitingCustomerReview ? (
                            <span className="inline-flex items-center gap-1 text-[hsl(var(--warning))]">
                              <AlertTriangle className="size-3.5" aria-hidden /> belum berjalan
                            </span>
                          ) : null}
                        </div>
                      </div>
                      <div className="list-row__aside">
                        <Link className="btn btn--quiet btn--sm" href={`/automations/${item.id}`}>
                          Buka
                        </Link>
                        <Switch
                          checked={item.status === 'active'}
                          disabled={busy === item.id}
                          onCheckedChange={(checked) => void toggle(item, checked)}
                          aria-label={item.status === 'active' ? `Nonaktifkan ${name}` : `Aktifkan ${name}`}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </section>

        <aside className="panel panel-pad space-y-4">
          <div className="space-y-1">
            <h2 className="panel-title">{en ? 'Automation summary' : 'Ringkasan otomasi'}</h2>
            <p className="text-xs leading-relaxed text-muted-foreground">
              {en
                ? 'Customer-facing rules always start as drafts until explicitly enabled.'
                : 'Otomasi yang mengirim pesan ke pelanggan selalu mulai sebagai draf sebelum diaktifkan.'}
            </p>
          </div>

          <dl className="kv">
            <div>
              <dt>{en ? 'Active rules' : 'Otomasi aktif'}</dt>
              <dd>{counts.active}</dd>
            </div>
            <div>
              <dt>{en ? 'Customer drafts' : 'Draf ke pelanggan'}</dt>
              <dd>{counts.draftCustomer}</dd>
            </div>
            <div>
              <dt>{en ? 'Runs in 7 days' : 'Jalan 7 hari terakhir'}</dt>
              <dd>{counts.totalRuns7d}</dd>
            </div>
          </dl>

          <div className="well space-y-1.5">
            <p className="text-xs font-semibold text-foreground">
              {en ? 'Supported triggers' : 'Pemicu yang tersedia'}
            </p>
            <ul className="space-y-1 text-xs leading-relaxed text-muted-foreground">
              <li>{en ? 'After a call finishes or drops' : 'Setelah panggilan selesai atau terputus'}</li>
              <li>{en ? 'When a customer request status changes' : 'Saat permintaan atau booking masuk'}</li>
              <li>{en ? 'Directly triggered by Agent Flow nodes' : 'Dipanggil langsung oleh node Alur agen'}</li>
            </ul>
          </div>

          <div className="flex flex-wrap gap-2">
            <Link href="/agents/alur" className="btn btn--sm">
              {en ? 'Open Agent flow' : 'Buka Alur & SOP'}
            </Link>
            <Link href="/settings#set-channels" className="btn btn--quiet btn--sm">
              {en ? 'Webhook key' : 'Webhook otomasi'}
            </Link>
          </div>
        </aside>
      </div>
    </div>
  );
}
