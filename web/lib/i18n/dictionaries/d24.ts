/**
 * Teks lintas layar untuk demo suara dan katalog kanal ("Segera Hadir").
 *
 * This file keeps the small shared copy that is still rendered, as ID/EN pairs,
 * so the same sentence is never copied into several page dictionaries.
 */

export const d24Id = {
  channels: {
    title: 'Kanal',
    whatsapp: 'WhatsApp Cloud API',
    activeNote: 'Aktif melalui Meta Embedded Signup.',
    soonTitle: 'Segera Hadir',
    soonNote: 'Belum tersedia.',
    messenger: 'Messenger',
    messengerNote: 'Setup manual di Pengaturan → Kanal.',
    instagram: 'Instagram DM',
    instagramNote: 'IG Professional tertaut Page (manual).',
    tiktok: 'TikTok',
    soonAria: '{name} — segera hadir',
  },
  demo: {
    unconfiguredTitle: 'Panggilan uji belum dikonfigurasi',
    unconfiguredBody:
      'Gunakan Uji agen berbasis teks.',
    signedUrlFailed: 'Gagal memulai panggilan uji.',
    connecting: 'Menghubungkan panggilan uji…',
    notConfiguredShort: 'Belum tersedia',
  },
};

export type D24Dict = typeof d24Id;

export const d24En: D24Dict = {
  channels: {
    title: 'Channels',
    whatsapp: 'WhatsApp Cloud API',
    activeNote: 'Active through Meta Embedded Signup.',
    soonTitle: 'Coming soon',
    soonNote: 'Not available yet.',
    messenger: 'Messenger',
    messengerNote: 'Manual setup in Settings → Channels.',
    instagram: 'Instagram DM',
    instagramNote: 'Page-linked IG Professional (manual).',
    tiktok: 'TikTok',
    soonAria: '{name} — coming soon',
  },
  demo: {
    unconfiguredTitle: 'Live call test is not configured',
    unconfiguredBody:
      'Use text Test agent.',
    signedUrlFailed: 'Failed to start test call.',
    connecting: 'Connecting the test call…',
    notConfiguredShort: 'Not available',
  },
};
