'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { TeamSettings } from '@/components/team-settings';
import { Bot, Building2, CircleHelp, KeyRound, MessageSquareText, ShieldCheck, Users } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { ErrorState } from '@/components/ui/error-state';
import { FieldError } from '@/components/ui/field-error';
import { Switch } from '@/components/ui/switch';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import AddressMapPreview from '@/components/address-map-preview';
import { useBusinessSettings, usePatchBusinessSettings, type BusinessPatch, type NotifyKind } from '@/lib/queries';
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
import { AgentTokensPanel } from '@/components/settings/agent-tokens-panel';
import { ModelSettingsForm } from '@/components/model/model-settings-form';
import { VoiceSetup } from '@/components/start/voice-setup';
import { fetchTeamSelf } from '@/lib/team';

type SectionKey = 'business' | 'channels' | 'agents' | 'model' | 'team' | 'privacy' | 'help';

const SECTION_ORDER: SectionKey[] = ['business', 'channels', 'agents', 'model', 'team', 'privacy', 'help'];

/** Tautan langsung lama yang masih dipakai dokumentasi/dukungan. */
const SECTION_HASH_ALIAS: Record<string, SectionKey> = { integrations: 'channels' };

const SECTION_HEADING = 'text-lg font-semibold leading-[1.35] tracking-[-0.015em]';
const SECTION_DESC = 'mt-1 mb-4 max-w-[64ch] text-sm leading-[1.6] text-muted-foreground';

/**
 * Pengaturan: hanya workspace dan akun (OPS-24).
 *
 * Navigasi memakai Clean Underline Tabs (DESIGN.md §5): satu strip transparan
 * di atas konten dengan garis rambut `border-b` dan indikator aktif teal 2px.
 * Tidak ada rail kiri, tidak ada pil abu-abu, tidak ada kartu di dalam kartu.
 * Semua bagian lama tetap ada — `business`, `channels`, `agents`, `team`,
 * `privacy`, `help` — dan tautan hash `#set-business`, `#set-channels`,
 * `#set-integrations`, `#set-agents`, `#set-team`, `#set-privacy`, `#set-help`
 * tetap memilih bagian yang benar saat halaman dibuka langsung. Bagian `model`
 * hanya muncul untuk pemilik dan memakai satu form bersama dengan onboarding;
 * `#set-model` jatuh kembali ke Profil bisnis sampai peran pemilik terkonfirmasi.
 *
 * Satu tombol "Simpan pengaturan" untuk seluruh halaman; draft lintas bagian
 * tidak dibuang saat berpindah. Pengaturan agen (sapaan, suara, alur, pagar,
 * pengetahuan) TIDAK diduplikasi di sini; bagian Kanal & Meta hanya
 * menjembatani ke Agent Studio dan Kanal.
 */
export default function SettingsPage() {
  const biz = useBusinessSettings();
  const patch = usePatchBusinessSettings();
  const { t, locale, setLocale } = useT();
  const s = t.account.settings;
  const en = locale === 'en';
  const [email, setEmail] = useState('');
  const [active, setActive] = useState<SectionKey>('business');
  const [showMap, setShowMap] = useState(false);
  const team = useQuery({ queryKey: ['team-self'], queryFn: fetchTeamSelf, retry: false });
  // The model API is owner-only: show the section only after the owner role is confirmed.
  const canManageModel = team.data?.actor?.role === 'owner';

  const [name, setName] = useState('');
  const [vertical, setVertical] = useState('');
  const [address, setAddress] = useState('');
  const [hours, setHours] = useState('');
  const [formInit, setFormInit] = useState(false);
  const [bizError, setBizError] = useState('');
  const [bizErrorDetail, setBizErrorDetail] = useState('');
  const [bizNameErr, setBizNameErr] = useState('');

  /** Pilih bagian sekaligus menjaga hash URL tetap bisa dibagikan. */
  function selectSection(next: SectionKey) {
    setActive(next);
    if (typeof window === 'undefined') return;
    const hash = `#set-${next}`;
    if (window.location.hash !== hash) window.history.replaceState(null, '', hash);
  }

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
      const mapped = SECTION_HASH_ALIAS[normalized] ?? normalized;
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
      selectSection('business');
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
      selectSection('business');
    }
  }

  const navItems: { key: SectionKey; label: string; icon: typeof Building2 }[] = [
    { key: 'business', label: s.sections.business, icon: Building2 },
    { key: 'channels', label: s.sections.channels, icon: MessageSquareText },
    { key: 'agents', label: en ? 'Agents & API' : 'Agen & API', icon: KeyRound },
    { key: 'team', label: s.sections.team, icon: Users },
    { key: 'privacy', label: s.sections.privacy, icon: ShieldCheck },
    { key: 'help', label: s.sections.help, icon: CircleHelp },
  ];
  if (canManageModel) {
    navItems.splice(3, 0, { key: 'model', label: s.sections.model, icon: Bot });
  }
  // Owner-only model tab without a setState-in-effect: a stored or hashed
  // `model` selection resolves to Business until the owner role is confirmed.
  // The API still refuses a non-owner, so this only decides what renders.
  const section = active === 'model' && !canManageModel ? 'business' : active;

  return (
    <div className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">{s.sub}</p>
        <Link href="/agents/config" className="btn btn--sm">{s.sections.openAgentStudio}</Link>
      </div>

      <Tabs value={section} onValueChange={(value) => selectSection(value as SectionKey)} className="min-w-0">
        <TabsList className="w-full justify-start overflow-x-auto" aria-label={s.sections.navLabel}>
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <TabsTrigger key={item.key} value={item.key} className="shrink-0 gap-2">
                <Icon size={15} aria-hidden />
                {item.label}
              </TabsTrigger>
            );
          })}
        </TabsList>

        {/* 1. Profil bisnis */}
        <TabsContent value="business" className="mt-4">
          <section id="set-business" data-section="business" className="space-y-4">
            <div>
              <h2 className={SECTION_HEADING}>{s.sections.business}</h2>
              <p className={SECTION_DESC}>
                {en
                  ? 'Name, category, address, and service hours appear in greetings and follow-up messages.'
                  : 'Nama, kategori, alamat, dan jam layanan dipakai pada sapaan dan pesan tindak lanjut.'}
              </p>
            </div>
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
        </TabsContent>

        {/* 2. Kanal & Meta */}
        <TabsContent value="channels" className="mt-4">
          <section id="set-channels" data-section="channels" className="space-y-4">
            <div>
              <h2 className={SECTION_HEADING}>{s.sections.channels}</h2>
              <p className={SECTION_DESC}>{s.sections.channelsBody}</p>
            </div>
            <SettingsChannelsSection layout="settings" />
          </section>
        </TabsContent>

        {/* 3. Agen & API (MCP) */}
        <TabsContent value="agents" className="mt-4">
          <section id="set-agents" data-section="agents" className="space-y-4">
            <div>
              <h2 className={SECTION_HEADING}>{en ? 'Agents & API' : 'Agen & API'}</h2>
              <p className={SECTION_DESC}>
                {en
                  ? 'Scoped tokens for your own AI agent. It can read the webhook settings, bind WhatsApp and publish the flow while you keep the WhatsApp access token to yourself.'
                  : 'Token berskope untuk agen AI Anda sendiri. Agen dapat membaca pengaturan webhook, menyambungkan WhatsApp, dan menerbitkan alur, sementara token akses WhatsApp tetap di tangan Anda.'}
              </p>
            </div>
            <AgentTokensPanel />
          </section>
        </TabsContent>

        {/* 4. Model AI (owner-only) */}
        <TabsContent value="model" className="mt-4">
          <section id="set-model" data-section="model" className="space-y-4">
            <div>
              <h2 className={SECTION_HEADING}>{s.sections.model}</h2>
              <p className={SECTION_DESC}>{s.sections.modelBody}</p>
            </div>
            <ModelSettingsForm variant="settings" />
            <VoiceSetup />
          </section>
        </TabsContent>

        {/* 5. Tim & notifikasi */}
        <TabsContent value="team" className="mt-4">
          <section id="set-team" data-section="team" className="space-y-4">
            <div>
              <h2 className={SECTION_HEADING}>{s.team.title}</h2>
              <p className={SECTION_DESC}>{s.notif.sub}</p>
            </div>

            <div className="set-row">
              <div>
                <p className="set-row__label">{s.profile.email}</p>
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
        </TabsContent>

        {/* 6. Privasi & data */}
        <TabsContent value="privacy" className="mt-4">
          <section id="set-privacy" data-section="privacy" className="space-y-4">
            <div>
              <h2 className={SECTION_HEADING}>{s.sections.privacy}</h2>
              <p className={SECTION_DESC}>
                {en
                  ? 'Consent, language, account security, and data removal requests.'
                  : 'Persetujuan, bahasa, keamanan akun, dan permintaan penghapusan data.'}
              </p>
            </div>

            <div className="set-row">
              <div>
                <p className="set-row__label">{t.common.language.label}</p>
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
        </TabsContent>

        {/* 7. Bantuan & FAQ */}
        <TabsContent value="help" className="mt-4">
          <section id="set-help" data-section="help" className="space-y-4">
            <div>
              <h2 className={SECTION_HEADING}>{s.sections.help}</h2>
              <p className={SECTION_DESC}>{t.help.subtitle}</p>
            </div>
            <SettingsHelpSection />
          </section>
        </TabsContent>
      </Tabs>

      {section === 'business' || section === 'team' || section === 'privacy' ? (
        <div className="sticky bottom-0 flex flex-wrap items-center gap-3 border-t border-[hsl(var(--hairline))] bg-[hsl(var(--card))] pt-4 pr-16">
          <button type="button" data-testid="settings-save" className="btn btn--primary" onClick={() => void saveAll()} disabled={patch.isPending}>
            {patch.isPending ? t.common.actions.saving : s.saveAll}
          </button>
        </div>
      ) : null}
    </div>
  );
}
