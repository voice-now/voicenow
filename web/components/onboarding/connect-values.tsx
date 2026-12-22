'use client';

import { useState } from 'react';
import { ExternalLink } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import {
  problemFrom,
  saveSecrets,
  type OnboardingState,
  type WizardProblem,
} from '@/lib/onboarding';
import { Field, InlineProblem, StepFrame, useFieldId } from '@/components/onboarding/wizard-parts';

const META_APPS = 'https://developers.facebook.com/apps/';
const SYSTEM_USERS = 'https://business.facebook.com/settings/system-users';
const APP_SECRET_SHAPE = /^[0-9a-fA-F]{32}$/;
const APP_ID_SHAPE = /^[0-9]{1,32}$/;
const ACCESS_TOKEN_SHAPE = /^EA[A-Z][A-Za-z0-9_-]*$/;

/** Meta user/System User tokens: EA plus an uppercase letter, over 100 chars. */
export function isValidMetaAccessToken(value: string): boolean {
  const token = value.trim();
  return token.length > 100 && ACCESS_TOKEN_SHAPE.test(token);
}

/** Resolve Meta App Dashboard Basic Settings when a valid App ID is filled. */
export function metaAppSettingsUrl(appId: string): string {
  const clean = appId.trim();
  return APP_ID_SHAPE.test(clean) ? `${META_APPS}${clean}/settings/basic/` : META_APPS;
}

function MetaExternalLink({
  href,
  label,
  className = 'text-xs',
  iconClassName = 'size-3.5',
}: {
  href: string;
  label: string;
  className?: string;
  iconClassName?: string;
}) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={
        'inline-flex items-center gap-1 rounded-sm font-medium text-primary hover:underline ' +
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ' +
        'active:opacity-80 ' +
        className
      }
    >
      <span>{label}</span>
      <ExternalLink className={`shrink-0 ${iconClassName}`} aria-hidden />
    </a>
  );
}

export function shouldWarnAboutExpiry(state: OnboardingState): boolean {
  const expiry = state.token_expiry;
  return expiry?.state === 'expiring' || expiry?.state === 'expired';
}

/**
 * D4: three values, checked in the browser first and again on the server.
 * A temporary token is accepted; a token with under seven days left shows the
 * amber warning and the way to replace it with a System User token.
 */
export function ValuesScreen({
  initial,
  total,
  onSaved,
}: {
  initial?: { app_id?: string; app_secret?: string; token?: string };
  total: number;
  onSaved: (state: OnboardingState) => void;
}) {
  const { t } = useT();
  const w = t.onboarding.wizard.values;
  const ids = {
    appId: useFieldId('app-id'),
    secret: useFieldId('app-secret'),
    token: useFieldId('token'),
  };
  const [appId, setAppId] = useState(initial?.app_id ?? '');
  const [secret, setSecret] = useState(initial?.app_secret ?? '');
  const [token, setToken] = useState(initial?.token ?? '');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState<WizardProblem | null>(null);
  const [saved, setSaved] = useState<OnboardingState | null>(null);
  const [saving, setSaving] = useState(false);

  function validate(): boolean {
    const next: Record<string, string> = {};
    if (!APP_ID_SHAPE.test(appId.trim())) next.app_id = w.invalidAppId;
    if (!APP_SECRET_SHAPE.test(secret.trim())) next.app_secret = w.invalidSecret;
    if (!isValidMetaAccessToken(token)) next.token = w.invalidToken;
    setErrors(next);
    const first = ['app_id', 'app_secret', 'token'].find((key) => next[key]);
    if (first) document.getElementById(ids[first === 'app_id' ? 'appId' : first === 'app_secret' ? 'secret' : 'token'])?.focus();
    return !first;
  }

  async function submit() {
    setProblem(null);
    if (!validate()) return;
    setSaving(true);
    try {
      const result = (await saveSecrets({
        app_id: appId.trim(),
        app_secret: secret.trim(),
        token: token.trim(),
      })) as OnboardingState;
      setSaved(result);
      if (!shouldWarnAboutExpiry(result)) onSaved(result);
    } catch (error) {
      const parsed = problemFrom(error);
      if (parsed.field) setErrors((current) => ({ ...current, [parsed.field as string]: parsed.message }));
      setProblem(parsed);
    } finally {
      setSaving(false);
    }
  }

  if (saved && shouldWarnAboutExpiry(saved)) {
    return (
      <StepFrame
        step={2}
        total={total}
        title={w.expiringTitle.replace('{hours}', String(saved.token_expiry?.hours_remaining ?? 0))}
        lead={w.expiringBody}
        footer={
          <>
            <MetaExternalLink
              href={SYSTEM_USERS}
              label={w.expiringLink}
              className="min-h-11 gap-1.5 text-sm"
              iconClassName="size-4"
            />
            <Button
              type="button"
              className="h-10 px-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50"
              onClick={() => onSaved(saved)}
            >
              {w.continueAnyway}
            </Button>
          </>
        }
      >
        <p className="rounded-lg border border-warning/40 bg-warning-soft px-3 py-2 text-sm text-warning">
          {w.expiringBody}
        </p>
      </StepFrame>
    );
  }

  const appBasicUrl = metaAppSettingsUrl(appId);

  return (
    <StepFrame
      step={2}
      total={total}
      title={w.title}
      lead={w.lead}
      footer={
        <Button
          type="button"
          className="h-10 px-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:opacity-50"
          loading={saving}
          disabled={saving}
          onClick={() => void submit()}
        >
          {saving ? w.saving : w.submit}
        </Button>
      }
    >
      <div className="max-w-md space-y-4">
        <Field
          id={ids.appId}
          label={w.appId}
          labelAction={<MetaExternalLink href={META_APPS} label={w.appIdLink} />}
          hint={w.appIdHint}
          error={errors.app_id}
          value={appId}
          onChange={setAppId}
          inputMode="numeric"
          autoComplete="off"
        />
        <Field
          id={ids.secret}
          label={w.appSecret}
          labelAction={<MetaExternalLink href={appBasicUrl} label={w.appSecretLink} />}
          hint={w.appSecretHint}
          error={errors.app_secret}
          value={secret}
          onChange={setSecret}
          type="password"
          autoComplete="new-password"
        />
        <Field
          id={ids.token}
          label={w.token}
          labelAction={<MetaExternalLink href={SYSTEM_USERS} label={w.tokenLink} />}
          hint={w.tokenHint}
          error={errors.token}
          value={token}
          onChange={setToken}
          type="password"
          autoComplete="new-password"
        />
        <InlineProblem problem={problem} />
      </div>
    </StepFrame>
  );
}
