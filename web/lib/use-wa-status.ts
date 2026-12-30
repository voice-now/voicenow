'use client';

/**
 * Status kanal WhatsApp (D-24) — **stateless**, tanpa QR.
 *
 * Sumber: `GET /api/integrations/meta` (status binding Meta WhatsApp Cloud API:
 * `connected`, `active`, `mode`, `reconnect_required`, `inbox`, `channels`).
 * Tidak ada polling QR, tidak ada endpoint `/api/tenant/*` (dihapus backend).
 *
 * Nilai `waStatus` sengaja mempertahankan tiga keadaan lama yang sudah dipakai
 * banyak layar, tetapi maknanya kini kanal resmi:
 * - `logged_in`  → nomor tertaut dan binding aktif;
 * - `qr_pending` → tertaut tetapi binding belum aktif (menunggu Meta/aktivasi);
 * - `offline`    → belum tertaut atau perlu penautan ulang;
 * - `unknown`    → pemeriksaan gagal (jaringan/auth), bukan bukti terputus;
 * - `loading`    → belum selesai dimuat.
 */

import { useCallback } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './api';

export type WaStatus = 'loading' | 'logged_in' | 'qr_pending' | 'offline' | 'unknown';
export type WaReconcileState = 'unknown' | 'pending' | 'active';

type MetaChannelStatus = {
  connected?: boolean | null;
  active?: boolean | null;
  verified?: boolean | null;
  reconnect_required?: boolean | null;
  enabled?: boolean | null;
  hub_configured?: boolean | null;
  mode?: 'standard' | 'coexistence' | null;
  phone_suffix?: string | null;
  inbox?: { ready?: boolean | null; reason?: string | null } | null;
};

export function useWaStatus() {
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: ['meta-channel'] as const,
    queryFn: () => apiFetch<MetaChannelStatus>('/api/integrations/meta'),
    // Kanal resmi berubah karena aksi Meta/pelanggan, bukan tiap detik: 15 dtk cukup,
    // dan kegagalan tidak diulang cepat (hindari badai 5xx saat backend sibuk).
    refetchInterval: (q) => (q.state.status === 'error' ? 30_000 : 15_000),
    retry: false,
    staleTime: 5_000,
    refetchOnWindowFocus: false,
  });

  const data = query.data;
  const waStatus: WaStatus = query.isPending
    ? 'loading'
    : query.isError || !data
      ? 'unknown'
      : data.reconnect_required
        ? 'offline'
        : data.connected && (data.active === false || data.verified === false)
          ? 'qr_pending'
          : data.connected
            ? 'logged_in'
            : 'offline';
  const reconcileState: WaReconcileState =
    waStatus === 'logged_in' ? 'active' : waStatus === 'qr_pending' ? 'pending' : 'unknown';

  const refresh = useCallback(async () => {
    await qc.invalidateQueries({ queryKey: ['meta-channel'] });
    await query.refetch();
  }, [qc, query]);

  const binding = query.isError || !data ? 'unknown'
    : data.reconnect_required === true ? 'reconnect'
    : data.connected === true && data.verified !== false ? 'linked'
    : data.connected === true ? 'unknown'
    : data.connected === false ? 'unbound' : 'unknown';

  return {
    waStatus,
    reconcileState,
    refresh,
    binding,
    mode: data?.mode ?? null,
    phoneSuffix: data?.phone_suffix ?? null,
    hubConfigured: data?.hub_configured === true,
  };
}
