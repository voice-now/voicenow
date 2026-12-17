'use client';

import { useEffect, useState } from 'react';
import { TeamSettings } from '@/components/team-settings';
import { useQuery } from '@tanstack/react-query';
import { ErrorState } from '@/components/ui/error-state';
import { FieldError } from '@/components/ui/field-error';
import { Switch } from '@/components/ui/switch';
import AddressMapPreview from '@/components/address-map-preview';
import { useBusinessSettings, usePatchBusinessSettings, type BusinessPatch, type NotifyKind } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';
import { apiErrorMessage, apiErrorDetail } from '@/lib/i18n/errors';
import type { Locale } from '@/lib/i18n/locale-context';
import { toast } from 'sonner';
import { MessageTemplates } from '../operations/components/message-templates';
import { InboxAiSettings } from './inbox-ai-settings';
import { AccountSecurity } from './account-security';
import { DeleteRequest } from './delete-request';
import { SettingsChannelsSection } from '@/components/settings/channels-integrations-section';
import { SettingsHelpSection } from '@/components/settings/help-section';
import { AgentTokensPanel } from '@/components/settings/agent-tokens-panel';
import { ModelSettingsForm } from '@/components/model/model-settings-form';
import { VoiceSetup } from '@/components/start/voice-setup';
import { fetchTeamSelf } from '@/lib/team';
import { SETTINGS_SECTION_EVENT } from '@/components/app-shell/settings-nav-pane';

type SectionKey = 'business' | 'channels' | 'agents' | 'model' | 'team' | 'privacy' | 'help';

const SECTION_ORDER: SectionKey[] = ['business', 'channels', 'agents', 'model', 'team', 'privacy', 'help'];

/** Tautan langsung lama yang masih dipakai dokumentasi/dukungan. */
const SECTION_HASH_ALIAS: Record<string, SectionKey> = { integrations: 'channels' };

const SECTION_HEADING = 'text-xl font-semibold leading-tight tracking-[-0.015em]';
const GROUP_HEADING = 'text-sm font-semibold text-foreground';
const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2';

/**
 * Settings: workspace and account only (OPS-24).
 *
 * Panel 2 (`SettingsNavPane`) chooses the section via `#set-*`; this page
 * renders only the active section across Panel 3 with no horizontal tabs.
 * Each section leads with one heading and its controls; helper text appears
 * only where it carries non-obvious meaning (validation, danger).
 * The single "Save settings" action belongs to Business profile, the only
 * section with drafted fields — every other control applies immediately.
 */
export default function SettingsPage() {
  const biz = useBusinessSettings();
  const patch = usePatchBusinessSettings();
  const { t, locale, setLocale } = useT();
  const s = t.account.settings;
  const en = locale === 'en';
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

  /** Pick a section and keep the URL hash shareable. */
  function selectSection(next: SectionKey) {
    setActive(next);
    if (typeof window === 'undefined') return;
    const hash = `#set-${next}`;
    if (window.location.hash !== hash) window.history.replaceState(null, '', hash);
    window.dispatchEvent(new CustomEvent(SETTINGS_SECTION_EVENT, { detail: next }));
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
    if (biz.data && !formInit) {
      setName(biz.data.name ?? '');
      setVertical(biz.data.vertical ?? '');
      setAddress(biz.data.address ?? '');
      setHours(biz.data.business_hours ?? '');
      setFormInit(true);
    }
  }, [biz.data, formInit]);

  // Sync the section with the URL hash (#set-channels, #set-help, ...) on direct links.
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
    window.addEventListener(SETTINGS_SECTION_EVENT, resolveHash);
    return () => {
      window.removeEventListener('hashchange', resolveHash);
      window.removeEventListener(SETTINGS_SECTION_EVENT, resolveHash);
    };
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

  const navItems: { key: SectionKey; label: string }[] = [
    { key: 'business', label: s.sections.business },
    { key: 'channels', label: s.sections.channels },
    { key: 'agents', label: en ? 'Agents & API' : 'Agen & API' },
    { key: 'team', label: s.sections.team },
    { key: 'privacy', label: s.sections.privacy },
    { key: 'help', label: s.sections.help },
  ];
  if (canManageModel) {
    navItems.splice(3, 0, { key: 'model', label: s.sections.model });
  }
  // Owner-only model section without a setState-in-effect: a stored or hashed
  // `model` selection resolves to Business until the owner role is confirmed.
  // The API still refuses a non-owner, so this only decides what renders.
  const section = active === 'model' && !canManageModel ? 'business' : active;

  const notifyKinds: NotifyKind[] = ['escalation', 'wa_disconnected', 'quota'];
  const bizStatus = biz.data?.status;

  return (
    <div className="min-w-0 w-full max-w-[920px] space-y-6 p-5 sm:p-6">
      <div className="min-[901px]:hidden">
        <label htmlFor="settings-section-select" className="sr-only">
          {s.sections.navLabel}
        </label>
        <select
          id="settings-section-select"
          data-testid="settings-section-select"
          className={`select w-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ${FOCUS_RING}`}
          value={section}
          onChange={(e) => selectSection(e.target.value as SectionKey)}
          aria-label={s.sections.navLabel}
        >
          {navItems.map((item) => (
            <option key={item.key} value={item.key}>{item.label}</option>
          ))}
        </select>
      </div>

      {/* Business profile */}
      {section === 'business' && (
        <section id="set-business" data-section="business" className="w-full space-y-5">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className={SECTION_HEADING}>{s.sections.business}</h2>
            {bizStatus ? (
              <span className="pill" data-tone={bizStatus === 'active' ? 'success' : 'neutral'}>
                {s.business.statusLabel[bizStatus] ?? bizStatus}
              </span>
            ) : null}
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
              <div className="grid w-full grid-cols-1 gap-4 lg:grid-cols-2">
                <label className="field" htmlFor="s-biz">
                  <span className="field__label">{s.business.name}</span>
                  <input
                    id="s-biz"
                    className={`input ${FOCUS_RING}`}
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
                    className={`select focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ${FOCUS_RING}`}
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
                    className={`input ${FOCUS_RING}`}
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                    placeholder={s.business.addressPlaceholder}
                  />
                </label>
                <label className="field" htmlFor="s-hours">
                  <span className="field__label">{s.business.hours}</span>
                  <input
                    id="s-hours"
                    className={`input ${FOCUS_RING}`}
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
                    className={`btn btn--sm ${FOCUS_RING}`}
                    onClick={() => setShowMap((prev) => !prev)}
                    aria-expanded={showMap}
                    data-testid="settings-map-toggle"
                  >
                    {showMap
                      ? (en ? 'Hide map' : 'Sembunyikan peta')
                      : (en ? 'Show map' : 'Tampilkan peta')}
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
      )}

      {/* Channels */}
      {section === 'channels' && (
        <section id="set-channels" data-section="channels" className="w-full space-y-5">
          <h2 className={SECTION_HEADING}>{s.sections.channels}</h2>
          <SettingsChannelsSection layout="settings" />
        </section>
      )}

      {/* Agents & API (MCP) */}
      {section === 'agents' && (
        <section id="set-agents" data-section="agents" className="w-full space-y-5">
          <h2 className={SECTION_HEADING}>{en ? 'Agents & API' : 'Agen & API'}</h2>
          <AgentTokensPanel />
        </section>
      )}

      {/* AI model (owner only) */}
      {section === 'model' && (
        <section id="set-model" data-section="model" className="w-full space-y-5">
          <h2 className={SECTION_HEADING}>{s.sections.model}</h2>
          <ModelSettingsForm variant="settings" />
          <VoiceSetup />
        </section>
      )}

      {/* Team & notifications */}
      {section === 'team' && (
        <section id="set-team" data-section="team" className="w-full space-y-6">
          <h2 className={SECTION_HEADING}>{s.sections.team}</h2>

          <div className="space-y-3">
            <h3 className={GROUP_HEADING}>{s.team.title}</h3>
            <TeamSettings />
          </div>

          <div className="space-y-1 border-t border-border pt-5">
            <h3 className={GROUP_HEADING}>{s.notif.title}</h3>
            {notifyKinds.map((kind) => (
              <div className="flex items-center justify-between gap-4 border-b border-border py-3 last:border-b-0" key={kind}>
                <p className="text-sm font-medium">{s.notif[kind].label}</p>
                <Switch
                  id={`n-${kind}`}
                  aria-label={s.notif[kind].label}
                  checked={notifyPrefs[kind] !== false}
                  onCheckedChange={(v) => setNotify(kind, v)}
                  disabled={!biz.data || patch.isPending}
                />
              </div>
            ))}
          </div>

          <div className="space-y-3 border-t border-border pt-5">
            <h3 className={GROUP_HEADING}>{en ? 'Quick actions' : 'Aksi cepat'}</h3>
            <MessageTemplates managementOnly onUse={() => {}} />
          </div>
        </section>
      )}

      {/* Privacy & security */}
      {section === 'privacy' && (
        <section id="set-privacy" data-section="privacy" className="w-full space-y-5">
          <h2 className={SECTION_HEADING}>{s.sections.privacy}</h2>

          <div className="set-row items-center">
            <label className="set-row__label" htmlFor="s-lang">{t.common.language.label}</label>
            <div className="field">
              <select
                className={`select focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ${FOCUS_RING}`}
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

          <InboxAiSettings />
          <AccountSecurity />
          <DeleteRequest />
        </section>
      )}

      {/* Help */}
      {section === 'help' && (
        <section id="set-help" data-section="help" className="w-full space-y-5">
          <h2 className={SECTION_HEADING}>{s.sections.help}</h2>
          <SettingsHelpSection />
        </section>
      )}

      {section === 'business' ? (
        <div className="sticky bottom-0 flex flex-wrap items-center gap-3 border-t border-border bg-card pt-4 pr-16">
          <button
            type="button"
            data-testid="settings-save"
            className={`btn btn--primary disabled:cursor-not-allowed disabled:opacity-60 ${FOCUS_RING}`}
            onClick={() => void saveAll()}
            disabled={patch.isPending}
          >
            {patch.isPending ? t.common.actions.saving : s.saveAll}
          </button>
        </div>
      ) : null}
    </div>
  );
}
