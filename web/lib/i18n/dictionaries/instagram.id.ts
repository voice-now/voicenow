/** Kamus setup manual Instagram DM — ID adalah sumber copy; EN wajib sama bentuknya. */
export type InstagramDict = {
  title: string;
  status: {
    connected: string;
    verificationNeeded: string;
    notConnected: string;
    checking: string;
  };
  fields: {
    pageId: string;
    pageIdPlaceholder: string;
    igId: string;
    igIdPlaceholder: string;
    accessToken: string;
    accessTokenPlaceholder: string;
    accessTokenHint: string;
  };
  errors: {
    pageId: string;
    igId: string;
    accessToken: string;
    save: string;
    verify: string;
    load: string;
    retry: string;
  };
  actions: {
    save: string;
    saving: string;
    verify: string;
    verifying: string;
  };
  callback: {
    label: string;
    copy: string;
    copied: string;
    copyFailed: string;
    localWarning: string;
  };
  verifyToken: {
    label: string;
    show: string;
    hide: string;
  };
  report: {
    title: string;
    asset: string;
    permissions: string;
    subscription: string;
    webhook: string;
    ok: string;
    attention: string;
    failed: string;
    skipped: string;
    missingPermissions: string;
    webhookReady: string;
    webhookNotReady: string;
    apps: string;
    fields: string;
    none: string;
    lastChecked: string;
  };
  saved: string;
  verified: string;
  verificationNeededNotice: string;
};

export const instagramId: InstagramDict = {
  title: 'Instagram DM',
  status: {
    connected: 'Terhubung',
    verificationNeeded: 'Perlu verifikasi',
    notConnected: 'Belum terhubung',
    checking: 'Memeriksa',
  },
  fields: {
    pageId: 'Page ID tertaut',
    pageIdPlaceholder: '123456789012345',
    igId: 'Instagram Professional Account ID',
    igIdPlaceholder: '17841400000000000',
    accessToken: 'Page access token',
    accessTokenPlaceholder: 'EAA... atau EAG...',
    accessTokenHint:
      'Diawali EA (mis. EAA atau EAG), lebih dari 100 karakter. Disimpan terenkripsi dan tidak ditampilkan lagi.',
  },
  errors: {
    pageId: 'Page ID harus berupa angka.',
    igId: 'Instagram account ID harus berupa angka.',
    accessToken:
      'Bukan Page access token. Token diawali EA (mis. EAA atau EAG), lebih dari 100 karakter, dan hanya berisi huruf, angka, _ atau -.',
    save: 'Kredensial Instagram DM belum tersimpan.',
    verify: 'Verifikasi Instagram DM gagal.',
    load: 'Status Instagram DM tidak dapat dimuat.',
    retry: 'Coba lagi',
  },
  actions: {
    save: 'Simpan kredensial',
    saving: 'Menyimpan…',
    verify: 'Verifikasi koneksi',
    verifying: 'Memverifikasi…',
  },
  callback: {
    label: 'Callback URL',
    copy: 'Salin',
    copied: 'Disalin',
    copyFailed: 'Gagal menyalin',
    localWarning:
      'Meta membutuhkan callback HTTPS publik. Atur PUBLIC_BASE_URL dan muat ulang halaman.',
  },
  verifyToken: {
    label: 'Verify token',
    show: 'Tampilkan',
    hide: 'Sembunyikan',
  },
  report: {
    title: 'Hasil verifikasi',
    asset: 'Halaman & akun Instagram',
    permissions: 'Izin',
    subscription: 'Langganan webhook',
    webhook: 'Webhook',
    ok: 'OK',
    attention: 'Perlu tindakan',
    failed: 'Gagal',
    skipped: 'Dilewati',
    missingPermissions: 'Belum ada: {list}',
    webhookReady: 'Callback HTTPS publik, App secret, dan verify token siap.',
    webhookNotReady: 'Callback HTTPS publik, App secret, dan verify token diperlukan.',
    apps: 'Aplikasi berlangganan: {count}',
    fields: 'Field: {list}',
    none: 'Tidak ada',
    lastChecked: 'Terakhir diperiksa {when} (Graph {version})',
  },
  saved: 'Kredensial Instagram DM tersimpan.',
  verified: 'Instagram DM terhubung.',
  verificationNeededNotice: 'Tersimpan, tetapi koneksi belum terverifikasi.',
};
