// META-ES-20261126: katalog kanal halaman Integrasi. Hanya kanal yang benar-benar
// bisa dihubungkan berstatus `available`; sisanya `planned` dan ditampilkan
// nonaktif ("belum tersedia"), bukan tombol yang belum berfungsi.
export type ChannelId = 'whatsapp' | 'messenger' | 'instagram';
export type ChannelStatus = 'available' | 'planned';
/** `icon` opsional: halaman memilih ikon visualnya sendiri agar katalog tetap data murni. */
export type ChannelOption = { id: ChannelId; status: ChannelStatus; icon?: string };

export const CHANNEL_OPTIONS: readonly ChannelOption[] = [
  { id: 'whatsapp', status: 'available' },
  { id: 'messenger', status: 'available' },
  { id: 'instagram', status: 'planned' },
];
