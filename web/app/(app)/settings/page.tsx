'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { TeamSettings } from '@/components/team-settings';
import { Bell, Building2, CircleHelp, CreditCard, Globe, MessageSquareText, ShieldCheck, UserRound, Users } from 'lucide-react';
import { ErrorState } from '@/components/ui/error-state';
import { FieldError } from '@/components/ui/field-error';
import { Switch } from '@/components/ui/switch';
import AddressMapPreview from '@/components/address-map-preview';
import { useBusinessSettings, useCredits, usePatchBusinessSettings, type BusinessPatch, type NotifyKind } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';
import { apiErrorMessage, apiErrorDetail } from '@/lib/i18n/errors';
import type { Locale } from '@/lib/i18n/locale-context';
import { toast } from 'sonner';
import { MessageTemplates } from '../operations/components/message-templates';
import { InboxConsent } from './inbox-consent';
import { AccountSecurity } from './account-security';
import { DeleteRequest } from './delete-request';
import { SettingsChannelsSection } from '@/components/settings/channels-integrations-section';
import { SettingsHelpSection } from '@/components/settings/help-section';

type SectionKey = 'business' | 'channels' | 'team' | 'credits' | 'privacy' | 'help';

const SECTION_ORDER: SectionKey[] = ['business', 'channels', 'team', 'credits', 'privacy', 'help'];


/**
 * Pengaturan: hanya workspace dan akun (OPS-24).
 *
 * Pola `.settings-shell`: navigasi kiri 220px dan satu kolom isi yang dipisah
 * garis hairline, tanpa kartu di dalam kartu. Satu tombol "Simpan pengaturan"
 * untuk seluruh halaman; draft lintas bagian tidak dibuang saat berpindah.
 *
 * Pengaturan agen (sapaan, suara, alur, pagar, pengetahuan) TIDAK diduplikasi
 * di sini; bagian Kanal & Meta hanya menjembatani ke Agent Studio dan Kanal.
 */
export default function SettingsPage() {
  const biz = useBusinessSettings();
  const patch = usePatchBusinessSettings();
  const credits = useCredits();
  const { t, locale, setLocale } = useT();
  const s = t.account.settings;
  const en = locale === 'en';
  const [email, setEmail] = useState('');
  const [active, setActive] = useState<SectionKey>('business');
  const [showMap, setShowMap] = useState(false);

  const [name, setName] = useState('');
  const [vertical, setVertical] = useState('');
  const [address, setAddress] = useState('');
  const [hours, setHours] = useState('');
  const [formInit, setFormInit] = useState(false);
  const [bizError, setBizError] = useState('');
  const [bizErrorDetail, setBizErrorDetail] = useState('');
  const [bizNameErr, setBizNameErr] = useState('');

  // LF-011: real owner email notifications stored on the tenant (missing key = on).
  const notifyPrefs = biz.data?.notify_prefs ?? {};
  const setNotify = (kind: NotifyKind, value: boolean) => {
    patch.mutate({ notify_prefs: { [kind]: value } }, {
      onSuccess: () => toast.success(s.notif.saved),
      onError: (e) => toast.error(apiErrorMessage(e, t.common.httpError), { description: apiErrorDetail(e) || undefined }),
    });
  };

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const { getSupabase } = await import('@/lib/supabase');
        const { data } = await getSupabase().auth.getSession();
        if (!cancelled) setEmail(data.session?.user?.email ?? '');
      } catch {}
    })();
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (biz.data && !formInit) {
      setName(biz.data.name ?? '');
      setVertical(biz.data.vertical ?? '');
      setAddress(biz.data.address ?? '');
      setHours(biz.data.business_hours ?? '');
      setFormInit(true);
    }
  }, [biz.data, formInit]);

  // Sinkronkan tab dengan hash URL (#set-channels, #set-help, dll.) jika pengguna membuka tautan langsung.
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const resolveHash = () => {
      const normalized = window.location.hash.replace(/^#(?:set-)?/, '');
      const mapped = normalized === 'integrations' ? 'channels' : normalized;
      if (SECTION_ORDER.includes(mapped as SectionKey)) {
        setActive(mapped as SectionKey);
      }
    };
    resolveHash();
    window.addEventListener('hashchange', resolveHash);
    return () => window.removeEventListener('hashchange', resolveHash);
  }, []);

  async function saveAll() {
    setBizError(''); setBizErrorDetail('');
    if (!name.trim()) {
      setBizNameErr(s.business.nameRequired);
      setActive('business');
      setTimeout(() => document.getElementById('s-biz')?.focus(), 50);
      return;
    }
    setBizNameErr('');
    try {
      const payload: BusinessPatch = {
        name: name.trim(),
        ...(vertical ? { vertical: vertical as BusinessPatch['vertical'] } : {}),
        address: address.trim(),
        business_hours: hours.trim(),
      };
      await patch.mutateAsync(payload);
      toast.success(s.savedAll);
    } catch (e) {
      setBizError(apiErrorMessage(e, t.common.httpError));
      setBizErrorDetail(apiErrorDetail(e));
      setActive('business');
    }
  }

  const navItems: { key: SectionKey; label: string; icon: typeof Building2 }[] = [
    { key: 'business', label: s.sections.business, icon: Building2 },
    { key: 'channels', label: s.sections.channels, icon: MessageSquareText },
    { key: 'team', label: s.sections.team, icon: Users },
    { key: 'credits', label: s.sections.credits, icon: CreditCard },
    { key: 'privacy', label: s.sections.privacy, icon: ShieldCheck },
    { key: 'help', label: s.sections.help, icon: CircleHelp },
  ];

  return (
    <div className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">{s.sub}</p>
        <Link href="/agents/config" className="btn btn--sm">{s.sections.openAgentStudio}</Link>
      </div>

      <div className="settings-shell">
        <nav className="settings-nav" role="tablist" aria-label={s.sections.navLabel}>
          {navItems.map((item) => {
            const Icon = item.icon;
            const isSelected = active === item.key;
            return (
              <button
                key={item.key}
                type="button"
                role="tab"
                id={`tab-${item.key}`}
                aria-selected={isSelected}
                aria-controls={`set-${item.key}`}
                className="settings-nav__link"
                data-active={isSelected ? 'true' : 'false'}
                onClick={() => setActive(item.key)}
              >
                <Icon size={15} aria-hidden />
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="settings-content">
          {/* 1. Profil bisnis */}
          {active === 'business' ? (
          <section className="settings-section" id="set-business" role="tabpanel" aria-labelledby="tab-business" data-section="business">
            <h2 className="settings-section__title">{s.sections.business}</h2>
            <p className="settings-section__desc">
              {en
                ? 'Name, category, address, and service hours appear in greetings and follow-up messages.'
                : 'Nama, kategori, alamat, dan jam layanan dipakai pada sapaan dan pesan tindak lanjut.'}
            </p>
            {biz.isPending ? (
              <div className="space-y-2" aria-label={s.business.loadingAria}>
                <span className="skeleton skeleton--row" style={{ display: 'block' }} />
                <span className="skeleton skeleton--row" style={{ display: 'block' }} />
              </div>
            ) : biz.isError || !biz.data ? (
              <ErrorState message={s.business.loadError} onRetry={() => biz.refetch()} />
            ) : (
              <div className="space-y-4">
                {biz.data.status ? (
                  <p className="flex items-center gap-2 text-sm text-muted-foreground">
                    {s.business.tenantStatus}
                    <span className="pill" data-tone={biz.data.status === 'active' ? 'success' : 'neutral'}>
                      {s.business.statusLabel[biz.data.status] ?? biz.data.status}
                    </span>
                  </p>
                ) : null}
                <div className="set-grid">
                  <label className="field" htmlFor="s-biz">
                    <span className="field__label">{s.business.name}</span>
                    <input
                      id="s-biz"
                      className="input"
                      value={name}
                      onChange={(e) => { setName(e.target.value); if (bizNameErr) setBizNameErr(''); }}
                      aria-invalid={!!bizNameErr}
                      aria-describedby={bizNameErr ? 's-biz-err' : undefined}
                      placeholder={s.business.namePlaceholder}
                    />
                    {bizNameErr ? <FieldError id="s-biz-err">{bizNameErr}</FieldError> : null}
                  </label>
                  <label className="field" htmlFor="s-cat">
                    <span className="field__label">{s.business.category}</span>
                    <select
                      id="s-cat"
                      className="select"
                      value={vertical}
                      onChange={(e) => setVertical(e.target.value)}
                    >
                      <option value="">{s.business.categoryPlaceholder}</option>
                      {Object.entries(t.common.vertical).map(([value, label]) => (
                        <option key={value} value={value}>{label}</option>
                      ))}
                    </select>
                  </label>
                  <label className="field" htmlFor="s-addr">
                    <span className="field__label">{s.business.address}</span>
                    <input
                      id="s-addr"
                      className="input"
                      value={address}
                      onChange={(e) => setAddress(e.target.value)}
                      placeholder={s.business.addressPlaceholder}
                    />
                  </label>
                  <label className="field" htmlFor="s-hours">
                    <span className="field__label">{s.business.hours}</span>
                    <input
                      id="s-hours"
                      className="input"
                      value={hours}
                      onChange={(e) => setHours(e.target.value)}
                      placeholder={s.business.hoursPlaceholder}
                    />
                  </label>
                </div>
                {address.trim() ? (
                  <div className="space-y-2">
                    <button
                      type="button"
                      className="btn btn--sm"
                      onClick={() => setShowMap((prev) => !prev)}
                      aria-expanded={showMap}
                      data-testid="settings-map-toggle"
                    >
                      {showMap
                        ? (en ? 'Hide map preview' : 'Sembunyikan pratinjau peta')
                        : (en ? 'Show map preview' : 'Tampilkan pratinjau peta')}
                    </button>
                    {showMap ? (
                      <div className="settings-map">
                        <AddressMapPreview address={address} title={s.business.addressMapTitle} />
                      </div>
                    ) : null}
                  </div>
                ) : null}
                {bizError ? (
                  <div role="alert">
                    <p className="text-sm text-[hsl(var(--destructive))]">{bizError}</p>
                    {bizErrorDetail ? <p className="mt-1 text-xs text-muted-foreground">{t.common.httpError.detailLabel}: {bizErrorDetail}</p> : null}
                  </div>
                ) : null}
              </div>
            )}
          </section>
          ) : null}

          {/* 2. Kanal & Meta */}
          {active === 'channels' ? (
          <section className="settings-section" id="set-channels" role="tabpanel" aria-labelledby="tab-channels" data-section="channels">
            <h2 className="settings-section__title">{s.sections.channels}</h2>
            <p className="settings-section__desc">{s.sections.channelsBody}</p>
            <SettingsChannelsSection layout="settings" />
          </section>
          ) : null}

          {/* 3. Tim & notifikasi */}
          {active === 'team' ? (
          <section className="settings-section" id="set-team" role="tabpanel" aria-labelledby="tab-team" data-section="team">
            <h2 className="settings-section__title">{s.team.title}</h2>
            <p className="settings-section__desc">{s.notif.sub}</p>

            <div className="set-row">
              <div>
                <p className="set-row__label">{s.profile.email}</p>
                <p className="set-row__desc">{s.profile.emailHelper}</p>
              </div>
              <div className="field">
                <input className="input" type="email" value={email} readOnly placeholder={t.common.state.loading} aria-label={s.profile.email} />
              </div>
            </div>

            <div className="set-row">
              <div>
                <p className="set-row__label">{s.team.title}</p>
                <p className="set-row__desc">{s.team.sub}</p>
              </div>
              <div className="field"><TeamSettings /></div>
            </div>

            {(['escalation', 'wa_disconnected', 'quota'] as NotifyKind[]).map((kind) => (
              <div className="set-row" key={kind}>
                <div>
                  <p className="set-row__label">{s.notif[kind].label}</p>
                  <p className="set-row__desc">{s.notif[kind].helper}</p>
                </div>
                <div className="flex items-center gap-2">
                  <Switch
                    id={`n-${kind}`}
                    aria-label={s.notif[kind].label}
                    checked={notifyPrefs[kind] !== false}
                    onCheckedChange={(v) => setNotify(kind, v)}
                    disabled={!biz.data || patch.isPending}
                  />
                  <span className="text-xs text-muted-foreground">
                    {notifyPrefs[kind] !== false ? s.notif.on : s.notif.off}
                  </span>
                </div>
              </div>
            ))}

            <div className="set-row">
              <div>
                <p className="set-row__label">{en ? 'Message quick actions' : 'Aksi cepat pesan'}</p>
                <p className="set-row__desc">
                  {en
                    ? 'Reusable messages for your team. They only fill a draft; they never send or change a status.'
                    : 'Pesan siap pakai untuk tim. Hanya mengisi draf; tidak mengirim atau mengubah status.'}
                </p>
              </div>
              <div className="field"><MessageTemplates managementOnly onUse={() => {}} /></div>
            </div>
          </section>
          ) : null}

          {/* 4. Kredit & paket */}
          {active === 'credits' ? (
          <section className="settings-section" id="set-credits" role="tabpanel" aria-labelledby="tab-credits" data-section="credits">
            <h2 className="settings-section__title">{s.sections.creditTitle}</h2>
            <p className="settings-section__desc">
              {en
                ? 'Plan, credit balance, and invoices are managed in Billing.'
                : 'Paket, saldo kredit, dan invoice dikelola di Tagihan.'}
            </p>
            <div className="set-row">
              <div>
                <p className="set-row__label">{t.common.shell.creditRemaining}</p>
                <p className="set-row__desc">{credits.data?.planCode ? credits.data.planCode.toUpperCase() : (en ? 'No plan yet' : 'Belum ada paket')}</p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                {credits.data ? (
                  <>
                    <p className="vn-tnum text-xl font-semibold">
                      {credits.data.remaining} / {credits.data.allocated}
                    </p>
                    <div className="h-1.5 w-full max-w-[180px] overflow-hidden rounded-full bg-secondary">
                      <div
                        className="h-full rounded-full bg-[hsl(var(--primary))]"
                        style={{ width: `${Math.min(100, Math.max(0, credits.data.usedPercent))}%` }}
                      />
                    </div>
                  </>
                ) : credits.isPending ? (
                  <span className="skeleton skeleton--text" style={{ display: 'block', width: 160 }} />
                ) : (
                  <p className="text-sm text-muted-foreground">{s.sections.creditUnavailable}</p>
                )}
                <Link href="/billing" className="btn btn--sm">{s.sections.openBilling}</Link>
              </div>
            </div>
          </section>
          ) : null}

          {/* 5. Privasi & data */}
          {active === 'privacy' ? (
          <section className="settings-section" id="set-privacy" role="tabpanel" aria-labelledby="tab-privacy" data-section="privacy">
            <h2 className="settings-section__title">{s.sections.privacy}</h2>
            <p className="settings-section__desc">
              {en
                ? 'Consent, language, account security, and data removal requests.'
                : 'Persetujuan, bahasa, keamanan akun, dan permintaan penghapusan data.'}
            </p>

            <div className="set-row">
              <div>
                <p className="set-row__label">{t.common.language.label}</p>
                <p className="set-row__desc">{en ? 'Applies immediately across the console.' : 'Berlaku seketika di seluruh console.'}</p>
              </div>
              <div className="field">
                <select
                  className="select"
                  id="s-lang"
                  data-testid="settings-language"
                  value={locale}
                  onChange={(e) => setLocale(e.target.value as Locale)}
                  aria-label={t.common.language.label}
                >
                  <option value="id">{t.common.language.id}</option>
                  <option value="en">{t.common.language.en}</option>
                </select>
              </div>
            </div>

            <div className="space-y-4 pt-4">
              <InboxConsent />
              <AccountSecurity />
              <DeleteRequest />
            </div>
          </section>
          ) : null}

          {/* 6. Bantuan & FAQ */}
          {active === 'help' ? (
          <section className="settings-section" id="set-help" role="tabpanel" aria-labelledby="tab-help" data-section="help">
            <h2 className="settings-section__title">{s.sections.help}</h2>
            <p className="settings-section__desc">{t.help.subtitle}</p>
            <SettingsHelpSection />
          </section>
          ) : null}

          {active === 'business' || active === 'team' || active === 'privacy' ? (
            <div className="sticky bottom-0 flex flex-wrap items-center gap-3 border-t border-[hsl(var(--hairline))] bg-[hsl(var(--card))] pt-4 pr-16">
              <button type="button" data-testid="settings-save" className="btn btn--primary" onClick={() => void saveAll()} disabled={patch.isPending}>
                {patch.isPending ? t.common.actions.saving : s.saveAll}
              </button>
              <p className="text-xs text-muted-foreground">
                {en ? 'One save applies to every section.' : 'Satu simpan berlaku untuk semua bagian.'}
              </p>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
