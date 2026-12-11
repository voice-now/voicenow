/**
 * Teks lintas layar untuk demo suara dan katalog kanal ("Segera Hadir").
 *
 * A self-hosted install sells no plans or credits, so the previous credit/plan
 * sections were removed together with the credit meter. This file keeps only the
 * copy that is still rendered, as ID/EN pairs, so the same sentence is never
 * copied into several page dictionaries.
 */

export const d24Id = {
  channels: {
    title: 'Kanal',
    whatsapp: 'WhatsApp Cloud API',
    activeNote: 'Aktif melalui Meta Embedded Signup.',
    soonTitle: 'Segera Hadir',
    soonNote: 'Belum tersedia di rilis ini. Kanal akan diumumkan saat siap.',
    messenger: 'Messenger',
    instagram: 'Instagram DM',
    tiktok: 'TikTok',
    soonAria: '{name} — segera hadir, belum tersedia',
  },
  demo: {
    unconfiguredTitle: 'Demo belum dikonfigurasi',
    unconfiguredBody:
      'Demo suara belum aktif di lingkungan ini. Anda tetap bisa meninggalkan nomor agar kami menghubungi saat demo siap.',
    signedUrlFailed: 'Demo belum dapat dimulai. Coba lagi beberapa saat lagi.',
    connecting: 'Menghubungkan ke agen demo…',
    notConfiguredShort: 'Demo belum tersedia',
  },
};

export type D24Dict = typeof d24Id;

export const d24En: D24Dict = {
  channels: {
    title: 'Channels',
    whatsapp: 'WhatsApp Cloud API',
    activeNote: 'Active through Meta Embedded Signup.',
    soonTitle: 'Coming soon',
    soonNote: 'Not available in this release yet. We will announce the channel when it is ready.',
    messenger: 'Messenger',
    instagram: 'Instagram DM',
    tiktok: 'TikTok',
    soonAria: '{name} — coming soon, not available yet',
  },
  demo: {
    unconfiguredTitle: 'Demo is not configured',
    unconfiguredBody:
      'The voice demo is not active in this environment yet. You can still leave your number and we will contact you when it is ready.',
    signedUrlFailed: 'The demo could not start. Please try again shortly.',
    connecting: 'Connecting to the demo agent…',
    notConfiguredShort: 'Demo not available yet',
  },
};
