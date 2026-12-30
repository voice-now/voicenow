/** Kamus Managed Cloud Social (Messenger & Instagram via Meta Hub) — ID/EN parity. */
export type MetaHubSocialDict = {
  title: string;
  connect: string;
  connecting: string;
  reconnect: string;
  reconnectAll: string;
  disconnect: string;
  disconnecting: string;
  refresh: string;
  status: {
    connected: string;
    reauthRequired: string;
    disabled: string;
    pending: string;
    unknown: string;
  };
  channels: {
    messenger: string;
    instagram: string;
  };
  handoffError: string;
  disconnectConfirm: string;
  disconnectError: string;
  loadError: string;
};

export const metaHubSocialId: MetaHubSocialDict = {
  title: 'Messenger & Instagram',
  connect: 'Hubungkan Messenger & Instagram',
  connecting: 'Membuka Meta Hub…',
  reconnect: 'Hubungkan ulang',
  reconnectAll: 'Tambah atau hubungkan ulang',
  disconnect: 'Putuskan koneksi',
  disconnecting: 'Memutuskan…',
  refresh: 'Periksa status',
  status: {
    connected: 'Terhubung',
    reauthRequired: 'Perlu penautan ulang',
    disabled: 'Terputus',
    pending: 'Menunggu aktivasi',
    unknown: 'Status tidak diketahui',
  },
  channels: {
    messenger: 'Messenger',
    instagram: 'Instagram DM',
  },
  handoffError: 'Tidak dapat memulai tautan Meta Hub.',
  disconnectConfirm: 'Koneksi kanal diputuskan.',
  disconnectError: 'Gagal memutuskan koneksi kanal.',
  loadError: 'Status Messenger & Instagram tidak dapat dimuat.',
};
