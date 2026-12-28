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
    soonNote: 'Belum tersedia di rilis ini. Kanal akan diumumkan saat siap.',
    messenger: 'Messenger',
    messengerNote: 'Setup manual halaman Meta di Pengaturan → Kanal.',
    instagram: 'Instagram DM',
    instagramNote: 'Akun Instagram Professional tertaut Page, setup manual di Pengaturan → Kanal.',
    tiktok: 'TikTok',
    soonAria: '{name} — segera hadir, belum tersedia',
  },
  demo: {
    unconfiguredTitle: 'Panggilan uji belum dikonfigurasi',
    unconfiguredBody:
      'Panggilan uji langsung belum dikonfigurasi di server ini. Gunakan Uji agen berbasis teks atau selesaikan penyiapan.',
    signedUrlFailed: 'Panggilan uji tidak dapat dimulai. Coba lagi nanti atau gunakan Uji agen berbasis teks.',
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
    soonNote: 'Not available in this release yet. We will announce the channel when it is ready.',
    messenger: 'Messenger',
    messengerNote: 'Manual Meta Page setup in Settings → Channels.',
    instagram: 'Instagram DM',
    instagramNote: 'Page-linked Instagram Professional account, manual setup in Settings → Channels.',
    tiktok: 'TikTok',
    soonAria: '{name} — coming soon, not available yet',
  },
  demo: {
    unconfiguredTitle: 'Live call test is not configured',
    unconfiguredBody:
      'Live call testing is not configured on this server. Use the text Test agent or finish setup.',
    signedUrlFailed: 'The test call could not start. Try again later or use the text Test agent.',
    connecting: 'Connecting the test call…',
    notConfiguredShort: 'Not available',
  },
};
