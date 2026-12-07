'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import ConsentCard, { recordConsent } from '@/components/onboarding/consent-card';
import { useT } from '@/lib/i18n/use-t';
import type { AcknowledgedSnapshot } from '@/lib/policy';

/**
 * Satu consent center untuk Inbox.
 *
 * Modal ini memakai kartu dan jalur tulis yang sama dengan `/start/consent`,
 * jadi tidak ada dua definisi "setuju" yang berbeda. Tenant/owner tetap
 * diambil dari sesi yang sedang login; tombol hanya aktif setelah notice
 * digulir sampai akhir dan checkbox dicentang.
 */
export function ConsentDialog({
  open,
  onOpenChange,
  tenantId,
  onAccepted,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  tenantId: string | null;
  onAccepted: () => void;
}) {
  const { t, locale } = useT();
  const [ready, setReady] = useState(false);
  const [snapshot, setSnapshot] = useState<AcknowledgedSnapshot | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  async function accept() {
    if (!tenantId || !ready || !snapshot || saving) return;
    setError('');
    setSaving(true);
    try {
      await recordConsent(tenantId, true, snapshot, {
        text: t.onboarding.consent.inboxDisclosure,
        locale: locale === 'en' ? 'en' : 'id',
      });
      onAccepted();
      onOpenChange(false);
    } catch (err) {
      console.error(err);
      setError(t.onboarding.start.consentError);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="vn-console max-h-[92dvh] overflow-y-auto !bg-card p-5 sm:max-w-3xl sm:p-6" data-testid="consent-dialog">
        <DialogHeader>
          <DialogTitle>{t.onboarding.start.consentTitle}</DialogTitle>
          <p className="text-sm leading-relaxed text-muted-foreground">{t.onboarding.start.consentLead}</p>
        </DialogHeader>

        {tenantId ? (
          <ConsentCard
            tenantId={tenantId}
            onReadyChange={setReady}
            onSnapshotChange={setSnapshot}
            flat
          />
        ) : (
          <p role="alert" className="text-sm text-destructive">
            {t.onboarding.start.consentError}
          </p>
        )}

        {error ? (
          <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm text-destructive">
            {error}
          </p>
        ) : null}

        <div className="flex flex-wrap items-center justify-end gap-2">
          <Button type="button" variant="outline" disabled={saving} onClick={() => onOpenChange(false)}>
            {t.onboarding.start.consentBack}
          </Button>
          <Button type="button" disabled={!tenantId || !ready || saving} onClick={() => void accept()}>
            {saving ? t.onboarding.start.consentSaving : t.onboarding.start.consentAgree}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
