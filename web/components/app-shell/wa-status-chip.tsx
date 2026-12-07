'use client';

import { useWaStatus } from '@/lib/use-wa-status';
import { useAgentMe } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';

/**
 * Pil status koneksi di topbar (OPS-24).
 *
 * Satu-satunya `.dot` di console, karena ini memang status koneksi langsung.
 * Sumber kebenaran tetap `useWaStatus` (GET /api/integrations/meta:
 * connected+active | connected+pending | belum tertaut | gagal diperiksa).
 * Warna selalu disertai teks; status tidak pernah dikarang dari fixture.
 */
export function WaStatusChip() {
  const { t, locale } = useT();
  const { waStatus, reconcileState } = useWaStatus();
  const { data: me } = useAgentMe();

  // Empty state: tenant draf belum punya kanal WhatsApp sama sekali. "Belum dapat
  // dipastikan" di sini menakutkan tanpa alasan; pil tampil sejak kanal ditautkan.
  if (waStatus === 'loading' || !me || me.status === 'draft' || me.status === 'provisioning') return null;

  const cleanLabel = (s: string) => s.replace(/\s*✓\s*$/g, '').trim();
  const view =
    waStatus === 'logged_in' && reconcileState !== 'unknown'
      ? { tone: 'success', label: cleanLabel(t.common.waStatus.connected) }
      : waStatus === 'logged_in' || waStatus === 'unknown'
        ? { tone: 'neutral', label: waStatus === 'unknown' ? t.common.waStatus.unknown : (locale === 'en' ? 'Checking WhatsApp' : 'Memeriksa WhatsApp') }
        : waStatus === 'qr_pending'
          ? { tone: 'warning', label: t.common.waStatus.qrPending }
          : { tone: 'danger', label: t.common.waStatus.offline };

  return (
    <span
      data-testid="wa-status-chip"
      data-status={waStatus}
      className="pill"
      data-tone={view.tone}
      role="status"
      title={view.label}
    >
      <span className="dot" aria-hidden />
      <span className="vn-status-label">{view.label}</span>
    </span>
  );
}
