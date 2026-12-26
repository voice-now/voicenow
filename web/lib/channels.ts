// Katalog kanal halaman Integrasi. WhatsApp, Messenger, dan Instagram DM
// (akun Professional yang tertaut ke Facebook Page) berstatus `available`.
// Instagram Login tanpa Page tetap di luar MVP ini.
export type ChannelId = 'whatsapp' | 'messenger' | 'instagram';
export type ChannelStatus = 'available' | 'planned';
/** `icon` opsional: halaman memilih ikon visualnya sendiri agar katalog tetap data murni. */
export type ChannelOption = { id: ChannelId; status: ChannelStatus; icon?: string };

export const CHANNEL_OPTIONS: readonly ChannelOption[] = [
  { id: 'whatsapp', status: 'available' },
  { id: 'messenger', status: 'available' },
  { id: 'instagram', status: 'available' },
];
