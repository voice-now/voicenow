/**
 * Kamus bersama: shell, nav, enum backend, satuan, dan pesan error.
 * Nilai kunci map enum = nilai mentah dari backend — jangan pernah diterjemahkan sebagai key.
 */
export type NavKey =
  | 'dashboard'
  | 'agents'
  | 'automations'
  | 'broadcasts'
  | 'knowledge'
  | 'calls'
  | 'reservations'
  | 'inbox'
  | 'analytics'
  | 'integrations'
  | 'settings'
  | 'billing'
  | 'activity'
  | 'help'
  | 'whatsapp';

export type CommonDict = {
  nav: { groupMain: string; groupAgen: string; groupOperasional: string; groupKonfigurasi: string; groupSettings: string; groupPantau: string; groupBentuk: string; groupLayani: string; groupKelola: string; items: Record<NavKey, string>; /** Halaman di luar nav — label breadcrumb, bukan slug URL. */ pages: { realtime: string; connect: string; flow: string; knowledge: string; callsDetail: string }; /** OPS-24 — bottom navigation mobile (≤900px): lima tujuan, label selaras rail. */ bottomNav: { label: string; items: { dashboard: string; inbox: string; calls: string; agents: string; settings: string } }; fallback: string };
  shell: {
    loading: string;
    logout: string;
    notifications: string;
    viewWebsite: string;
    adminPanel: string;
    expandSidebar: string;
    collapseSidebar: string;
    openSidebar: string;
    checkingSession: string;
    checkingAccess: string;
    search: string;
    searchPlaceholder: string;
    pagesGroup: string;
    reservationsGroup: string;
    noResults: string;
    noBusiness: string;
    createBusiness: string;
    usageTitle: string;
    creditRemaining: string;
    creditLoading: string;
    creditUnavailable: string;
    creditFrom: string;
    creditIncludesTopup: string;
    creditExhausted: string;
    trialCreditExhausted: string;
    trialNotStarted: string;
    trialQuotaLabel: string;
    waNotConnectedShort: string;
    connectShort: string;
    creditTopUp: string;
    viewBilling: string;
    planLabel: string;
    menu: string;
    testAgent: string;
    searchQuick: string;
    searchQuickHint: string;
    commandTitle: string;
    commandPages: string;
    commandEmpty: string;
    roleOwner: string;
    roleStaff: string;
    switchWorkspace: string;
    statusAwaitingQr: string;
    statusDraft: string;
    statusProvisioning: string;
    statusActive: string;
    statusSuspended: string;
    statusExpired: string;
    adminBadge: string;
  };
  state: { loading: string; empty: string; errorTitle: string; errorDesc: string; retry: string; notFound: string; notFoundDesc: string; backHome: string };
  language: { label: string; id: string; en: string; switcher: string };
  waStatus: {
    connected: string;
    connectedShort: string;
    qrPending: string;
    waitingScan: string;
    offline: string;
    unknown: string;
    notConnected: string;
    loading: string;
    sessionExpired: string;
    qrUnavailable: string;
    /** D-24: status lama era container; kini dipakai untuk 'memeriksa koneksi'. */
    preparing: string;
  };
  vertical: Record<'villa' | 'restaurant' | 'clinic' | 'retail' | 'properti' | 'logistik' | 'sales_meeting', string>;
  callResult: Record<'reservasi' | 'terjawab' | 'tidak_terjawab', string>;
  reservationStatus: Record<'confirmed' | 'pending' | 'done' | 'cancelled' | 'new', string>;
  ticketStatus: Record<'open' | 'confirmed' | 'escalated' | 'cancelled' | 'completed', string>;
  /** Template AGEN untuk alur (bukan jenis bisnis). */
  agentTemplate: Record<'receptionist' | 'support' | 'sales' | 'blank', string>;
  template: Record<'restoran' | 'villa' | 'klinik' | 'retail' | 'kustom', string>;
  readiness: Record<'template' | 'voice' | 'prompt' | 'escalation' | 'integration', string>;
  agentLanguage: Record<'id' | 'en' | 'auto', string>;
  units: { sec: string; min: string; ms: string; minute: string };
  /** TRL-04 — banner status trial/kuota di shell aplikasi. Muncul hanya bila ada yang perlu dikatakan. */
  /** Status paket untuk kartu sidebar dan Tagihan (empty state 17 Nov). */
  plan: {
    trialTitle: string;
    notStarted: string;
    trialLeft: string;
    paidTitle: string;
    paidLeft: string;
    endedTitle: string;
    endedLine: string;
  };
  /** Empty state halaman kerja selama tenant belum aktif. {persona}, {done}, {total}. */
  setupEmpty: {
    cta: string;
    requests: { title: string; body: string };
    calls: { title: string; body: string };
    inbox: { title: string; body: string };
    analytics: { title: string; body: string };
  };
  /** Widget chat support (EMPTY-STATE-20261117). */
  support: {
    title: string;
    teamTitle: string;
    open: string;
    close: string;
    unread: string;
    greeting: string;
    quick: [string, string, string];
    placeholder: string;
    send: string;
    handoff: string;
    thinking: string;
    error: string;
    you: string;
    ai: string;
    staff: string;
    closedNote: string;
  };
  trialBanner: {
    notStarted: string;
    connect: string;
    status: string;
    viewPlans: string;
    choosePlan: string;
    exhausted: string;
    ended: string;
    lowPaid: string;
    topUp: string;
    dismiss: string;
  };
  httpError: {
    network: string;
    unauthorized: string;
    forbidden: string;
    notFound: string;
    tooLarge: string;
    rateLimited: string;
    server: string;
    generic: string;
    detailLabel: string;
  };
  authError: {
    invalidCredentials: string;
    emailNotConfirmed: string;
    userExists: string;
    weakPassword: string;
    rateLimited: string;
    samePassword: string;
    generic: string;
  };
  formErrors: {
    missingCount: string;
    fieldRequired: string;
    invalidEmail: string;
    passwordShort: string;
    fixMarked: string;
  };
  callError: { insecure: string; micDenied: string; micMissing: string; other: string };
  browserPreview: {
    preview_consent_required: string; preview_draft_required: string; preview_publish_required: string;
    preview_callback_not_isolated: string;
    preview_active_mode: string;
    preview_limit: string; preview_unavailable: string; preview_try_again: string;
    preview_owner_required: string; preview_login_required: string; preview_closed: string;
  };
  palette: { placeholder: string; pages: string; bookings: string; tips: string; tipsDesc: string; noName: string; noResultsFor: string };
  sse: { navRejectedTenant: string; navRejectedUrl: string };
  actions: {
    save: string;
    saving: string;
    cancel: string;
    back: string;
    next: string;
    retry: string;
    refresh: string;
    copy: string;
    copied: string;
    close: string;
    delete: string;
    edit: string;
    export: string;
  };
};

export const commonId: CommonDict = {
  nav: {
    groupMain: 'Beranda',
    groupAgen: 'Agen',
    groupOperasional: 'Operasional',
    groupKonfigurasi: 'Konfigurasi',
    groupSettings: 'Akun',
    groupPantau: 'Pantau bisnis',
    groupBentuk: 'Bentuk agen',
    groupLayani: 'Layani pelanggan',
    groupKelola: 'Kelola akun',
    items: {
      dashboard: 'Dashboard',
      agents: 'Agent Studio',
      automations: 'Otomasi',
      broadcasts: 'Broadcast',
      knowledge: 'Basis Pengetahuan',
      calls: 'Panggilan',
      reservations: 'Permintaan',
      inbox: 'Inbox',
      analytics: 'Analitik',
      integrations: 'Integrasi',
      settings: 'Pengaturan',
      billing: 'Tagihan',
      activity: 'Aktivitas',
      help: 'Bantuan',
      whatsapp: 'Kanal & Meta',
    },
    pages: { realtime: 'Uji Agen', connect: 'Hubungkan WhatsApp', flow: 'Alur agen',
        knowledge: 'Pengetahuan', callsDetail: 'Detail panggilan' },
    // OPS-03 — label tab bawah (bukan salinan item rail: "Meja depan" = dashboard).
    bottomNav: {
      label: 'Navigasi utama',
      items: {
        dashboard: 'Dashboard',
        inbox: 'Inbox',
        calls: 'Panggilan',
        agents: 'Agen',
        settings: 'Pengaturan',
      },
    },
    fallback: 'Voice Now',
  },
  shell: {
    loading: 'Memuat…',
    logout: 'Keluar',
    notifications: 'Notifikasi',
    viewWebsite: 'Lihat Website',
    adminPanel: 'Panel Admin',
    expandSidebar: 'Perbesar sidebar',
    collapseSidebar: 'Perkecil sidebar',
    openSidebar: 'Buka sidebar',
    checkingSession: 'Memeriksa sesi',
    checkingAccess: 'Memeriksa akses',
    search: 'Cari',
    searchPlaceholder: 'Cari halaman atau reservasi…',
    pagesGroup: 'Halaman',
    reservationsGroup: 'Reservasi',
    noResults: 'Tidak ada hasil.',
    noBusiness: 'Belum ada bisnis',
    createBusiness: 'Buat bisnis',
    usageTitle: 'Pemakaian',
    creditRemaining: 'Sisa kredit',
    creditLoading: 'Memuat saldo kredit…',
    creditUnavailable: 'Saldo kredit belum dapat dimuat',
    creditFrom: 'Dari {credits} kredit',
    creditIncludesTopup: 'Termasuk {credits} kredit top-up',
    creditExhausted: 'Kredit habis',
    trialCreditExhausted: 'Kredit trial habis',
    trialNotStarted: 'Trial belum dimulai',
    trialQuotaLabel: 'Kuota trial',
    waNotConnectedShort: 'WA belum terhubung',
    connectShort: 'Hubungkan',
    creditTopUp: 'Tambah kredit',
    viewBilling: 'Lihat tagihan',
    planLabel: 'Paket',
    menu: 'Buka menu',
    testAgent: 'Uji agen',
    searchQuick: 'Cari',
    searchQuickHint: 'Cari halaman, percakapan, atau panggilan',
    commandTitle: 'Pencarian cepat',
    commandPages: 'Halaman',
    commandEmpty: 'Tidak ada yang cocok.',
    roleOwner: 'Pemilik',
    roleStaff: 'Staf',
    switchWorkspace: 'Ruang kerja',
    statusAwaitingQr: 'menunggu koneksi WhatsApp',
    statusDraft: 'Draf, belum terbit',
    statusProvisioning: 'menyiapkan',
    statusActive: 'aktif',
    statusSuspended: 'ditangguhkan',
    statusExpired: 'berakhir',
    adminBadge: 'Admin',
  },
  state: {
    loading: 'Memuat…',
    empty: 'Belum ada data',
    errorTitle: 'Terjadi kesalahan',
    errorDesc: 'Data gagal dimuat. Coba lagi.',
    retry: 'Coba lagi',
    notFound: 'Halaman tidak ditemukan',
    notFoundDesc: 'Halaman yang Anda cari tidak ada atau sudah dipindahkan.',
    backHome: 'Kembali ke Dashboard',
  },
  language: { label: 'Bahasa interface', id: 'Bahasa Indonesia', en: 'English', switcher: 'Ganti bahasa' },
  waStatus: {
    connected: 'Terhubung ✓',
    connectedShort: 'Terhubung',
    qrPending: 'Menunggu penautan WhatsApp…',
    waitingScan: 'Menunggu penautan WhatsApp',
    offline: 'Belum terhubung, kanal WhatsApp belum siap',
    unknown: 'Status WhatsApp belum dapat dipastikan',
    notConnected: 'Belum terhubung',
    loading: 'Memuat…',
    sessionExpired: 'Koneksi kedaluwarsa, hubungkan ulang nomor Anda',
    qrUnavailable: 'Koneksi WhatsApp belum tersedia, ulangi pendaftaran Meta',
    preparing: 'Memeriksa koneksi WhatsApp, cukup tunggu sebentar…',
  },
  vertical: {
    villa: 'Hotel / Villa / Homestay',
    restaurant: 'Restoran & Kafe',
    clinic: 'Klinik & Spa',
    retail: 'Retail & Toko',
    properti: 'Properti & Agen',
    logistik: 'Logistik & Kurir',
    sales_meeting: 'Sales Meeting',
  },
  callResult: { reservasi: 'Reservasi', terjawab: 'Terjawab', tidak_terjawab: 'Tidak terjawab' },
  reservationStatus: {
    confirmed: 'Dikonfirmasi',
    pending: 'Perlu konfirmasi',
    done: 'Selesai',
    cancelled: 'Dibatalkan',
    new: 'Baru',
  },
  ticketStatus: {
    open: 'Perlu Konfirmasi',
    confirmed: 'Terkonfirmasi',
    escalated: 'Perlu Bantuan',
    cancelled: 'Dibatalkan',
    completed: 'Selesai',
  },
  /** Template AGEN (alur), bukan jenis bisnis. */
  agentTemplate: { receptionist: 'Resepsionis', support: 'Layanan pelanggan', sales: 'Penjualan', blank: 'Mulai dari nol' },
  template: {
    restoran: 'Restoran',
    villa: 'Villa',
    klinik: 'Klinik & Spa',
    retail: 'Retail',
    kustom: 'Kustom',
  },
  readiness: {
    template: 'Template dipilih',
    voice: 'Suara dipilih',
    prompt: 'Kepribadian agen diisi',
    escalation: 'Eskalasi disetel',
    integration: 'WhatsApp terhubung',
  },
  agentLanguage: { id: 'Indonesia', en: 'English', auto: 'Indonesia, English, Auto-detect' },
  units: { sec: 'dtk', min: 'mnt', ms: 'mdtk', minute: 'menit' },
  plan: {
    trialTitle: 'Coba gratis',
    notStarted: '{credits} kredit untuk {days} hari setelah WhatsApp terhubung.',
    trialLeft: 'Sisa {minutes} menit, berakhir {date}',
    paidTitle: 'Paket {plan}',
    paidLeft: '{remaining} dari {total} menit tersisa',
    endedTitle: 'Masa coba berakhir',
    endedLine: 'Pilih paket agar agen menyala lagi.',
  },
  setupEmpty: {
    cta: 'Lanjutkan persiapan, {done} dari {total}',
    requests: { title: 'Belum ada permintaan', body: '{persona} mulai mencatat setelah terbit dan WhatsApp terhubung.' },
    calls: { title: 'Belum ada panggilan', body: '{persona} mulai menjawab setelah terbit dan WhatsApp terhubung.' },
    inbox: { title: 'Belum ada chat', body: '{persona} mulai membalas chat setelah terbit dan WhatsApp terhubung.' },
    analytics: { title: 'Belum ada angka', body: 'Angka muncul setelah {persona} terbit dan menerima panggilan pertama.' },
  },
  support: {
    title: 'Asisten Voice Now',
    teamTitle: 'Tim Voice Now',
    open: 'Chat dengan tim Voice Now',
    close: 'Tutup chat',
    unread: 'Ada balasan baru dari tim',
    greeting: 'Halo! Saya bisa membantu menyiapkan agen Anda atau menjawab soal paket.',
    quick: ['Langkah saya berikutnya apa?', 'Kapan trial mulai?', 'Bicara dengan tim'],
    placeholder: 'Tulis pertanyaan…',
    send: 'Kirim',
    handoff: 'Teruskan ke tim',
    thinking: 'Asisten sedang menulis…',
    error: 'Pesan gagal terkirim. Coba lagi.',
    you: 'Anda',
    ai: 'Asisten',
    staff: 'Tim Voice Now',
    closedNote: 'Percakapan dengan tim disimpan 30 hari.',
  },
  trialBanner: {
    notStarted:
      'Trial 7 hari baru mulai saat WhatsApp tersambung, agen yang tidak pernah tersambung dihentikan setelah 7 hari, konfigurasi Anda tetap tersimpan.',
    connect: 'Sambungkan WhatsApp',
    status: 'Sisa {credits} kredit trial hingga {date}.',
    viewPlans: 'Lihat paket',
    choosePlan: 'Pilih paket',
    exhausted: 'Kredit trial habis. AI dijeda sampai tersedia kredit.',
    ended: 'Masa coba berakhir. AI dijeda karena saldo kredit habis.',
    lowPaid: 'Sisa {credits} kredit.',
    topUp: 'Tambah kredit',
    dismiss: 'Tutup pemberitahuan',
  },
  httpError: {
    network: 'Tidak terhubung ke server. Periksa koneksi internet Anda lalu coba lagi.',
    unauthorized: 'Sesi habis, silakan login kembali.',
    forbidden: 'Anda tidak punya akses ke tindakan ini.',
    notFound: 'Data tidak ditemukan.',
    tooLarge: 'Berkas terlalu besar.',
    rateLimited: 'Terlalu banyak permintaan. Tunggu sebentar lalu coba lagi.',
    server: 'Server sedang bermasalah. Coba lagi beberapa saat.',
    generic: 'Permintaan gagal. Coba lagi.',
    detailLabel: 'Detail teknis',
  },
  authError: {
    invalidCredentials: 'Email atau kata sandi salah.',
    emailNotConfirmed: 'Email belum dikonfirmasi. Cek kotak masuk Anda.',
    userExists: 'Email ini sudah terdaftar. Silakan masuk.',
    weakPassword: 'Kata sandi terlalu lemah, minimal 8 karakter.',
    rateLimited: 'Terlalu banyak percobaan. Tunggu beberapa menit lalu coba lagi.',
    samePassword: 'Kata sandi baru harus berbeda dari yang lama.',
    generic: 'Gagal memproses permintaan. Coba lagi.',
  },
  formErrors: {
    missingCount: '{n} field wajib belum diisi',
    fieldRequired: 'Field ini wajib diisi',
    invalidEmail: 'Masukkan alamat email yang valid',
    passwordShort: 'Kata sandi minimal 8 karakter',
    fixMarked: 'Perbaiki field bertanda merah untuk melanjutkan.',
  },
  browserPreview: {
    preview_consent_required: 'Setujui ketentuan penyiapan sebelum menguji suara.',
    preview_draft_required: 'Uji suara ini tersedia untuk bisnis draf sebelum WhatsApp terhubung dan trial aktif.',
    preview_publish_required: 'Simpan dan terbitkan draf agen di Agent Studio sebelum menguji suara.',
    preview_active_mode: 'Bisnis aktif memakai Uji otomatis untuk simulasi agen yang terbit. Panggilan browser gratis ini khusus penyiapan awal.',
    preview_callback_not_isolated: 'Uji suara menunggu pengaturan callback yang terisolasi. Gunakan Tes Manual dulu.',
    preview_limit: 'Tiga kesempatan uji suara sudah dipakai. Anda dapat melanjutkan dengan tes manual.',
    preview_unavailable: 'Layanan uji suara belum tersedia. Coba lagi atau gunakan tes manual.',
    preview_try_again: 'Draf atau status agen berubah. Muat ulang lalu coba lagi.',
    preview_owner_required: 'Uji suara tersedia bagi pemilik bisnis.',
    preview_login_required: 'Masuk lagi untuk menguji suara.',
    preview_closed: 'Uji suara sementara ditutup.',
  },
  callError: {
    insecure: 'Mikrofon butuh HTTPS. Buka lewat alamat https:// atau localhost.',
    micDenied: 'Akses mikrofon ditolak. Izinkan mikrofon di pengaturan browser.',
    micMissing: 'Mikrofon tidak terdeteksi di perangkat ini.',
    other: 'Panggilan gagal. Coba lagi.',
  },
  palette: {
    placeholder: 'Cari reservasi, pelanggan, atau halaman...',
    pages: 'Halaman',
    bookings: 'Booking',
    tips: 'Tips',
    tipsDesc: 'Ketik nama pelanggan atau ID reservasi untuk langsung melompat. Tekan ⌘K kapan saja.',
    noName: 'Tanpa nama',
    noResultsFor: 'Tidak ada hasil untuk “{q}”',
  },
  sse: {
    navRejectedTenant: 'Navigasi ditolak, tenant tidak sesuai',
    navRejectedUrl: 'Navigasi ditolak, URL tidak diizinkan',
  },
  actions: {
    save: 'Simpan',
    saving: 'Menyimpan…',
    cancel: 'Batal',
    back: 'Kembali',
    next: 'Lanjut',
    retry: 'Coba lagi',
    refresh: 'Muat ulang',
    copy: 'Salin',
    copied: 'Disalin',
    close: 'Tutup',
    delete: 'Hapus',
    edit: 'Ubah',
    export: 'Ekspor',
  },
};
