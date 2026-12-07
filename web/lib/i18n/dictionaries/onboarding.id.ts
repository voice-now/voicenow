/** Kamus onboarding — ID adalah sumber copy; tipe di file ini yang dijaga parity-nya oleh onboarding.en.ts. */
export type OnboardingDict = {
  /** Halaman /connect — persetujuan lalu Meta Embedded Signup, satu arah. */
  connect: {
    title: string;
    leadConsent: string;
    leadMeta: string;
    leadConnected: string;
    loading: string;
    noTenant: string;
    startSetup: string;
    statusUnavailable: string;
    connectedTitle: string;
    connectedBody: string;
    chatOnly: string;
    callingNotAvailable: string;
    callingEnabled: string;
    openDashboard: string;
    stepsTitle: string;
    stepConsent: string;
    stepMeta: string;
    stepDone: string;
    help: string;
    helpLink: string;
  };
  /** Alur /start (Fase 0): tiga layar sebelum console terbuka. */
  start: {
    step1: string;
    stepConsent: string;
    stepTemplate: string;
    businessTitle: string;
    businessLead: string;
    changeLater: string;
    next: string;
    saving: string;
    error: string;
    consentTitle: string;
    consentLead: string;
    consentBack: string;
    consentAgree: string;
    consentAgreeTest: string;
    consentSaving: string;
    consentError: string;
    step2: string;
    voiceTitle: string;
    voiceLead: string;
    back: string;
    listen: string;
    voiceRequired: string;
    previewFailed: string;
    loadingVoices: string;
    showAll: string;
    showFewer: string;
    step3: string;
    previewTitle: string;
    previewLead: string;
    consentAgreeVoice: string;
    previewCallAction: string;
    previewCallStart: string;
    previewCallConsentLead: string;
    previewCallPublishLead: string;
    previewCallPublish: string;
    previewCallPublishError: string;
    previewCallUnavailable: string;
    setupTitle: string;
    setupFeatures: string[];
    setupNote: string;
    loadingDraft: string;
    draftUnavailable: string;
    draftMissing: string;
    retry: string;
    templateTitle: string;
    loadingTemplates: string;
    templatesUnavailable: string;
    templatesEmpty: string;
    templateIncludes: string;
    templateNeedLabels: Record<string, string>;
    templatePhone: string;
    templatePhoneHelp: string;
    templatePhoneRequired: string;
    templatePhoneInvalid: string;
    templateSavedWithNotes: string;
    templateContinue: string;
    voicesUnavailable: string;
    voicesEmpty: string;
    voiceLater: string;
    previewQuestion: string;
    previewExample: string;
    previewTry: string;
    previewSpeaker: string;
    previewError: string;
    previewSkip: string;
    templateOptions: Record<'receptionist' | 'support' | 'sales' | 'blank', { name: string; desc: string }>;
  };
  /** Milik shell wizard: dipakai lebih dari satu step (tombol + error bersama). */
  nav: { saveNext: string; tenantNotFound: string; logout: string; loggingOut: string; logoutFailed: string };
  paymentReturn: { title: string; checking: string; pending: string; paid: string; expired: string; failed: string; denied: string; note: string; retry: string; continue: string; support: string };
  business: {
    nameLabel: string;
    namePlaceholder: string;
    nameRequired: string;
    verticalLabel: string;
    verticalRequired: string;
    /** key = VERTICALS id yang dikirim ke kolom tenants.vertical — jangan diterjemahkan. */
    verticals: Record<'villa' | 'restaurant' | 'clinic' | 'retail' | 'properti' | 'logistik', { label: string; desc: string }>;
    /** Temuan uji 20 Sep #1: template alur TIDAK dipilih ulang — mengikuti jenis bisnis. */
    flowNote: string;
    cityLabel: string;
    cityPlaceholder: string;
    cityHint: string;
    region: {
      province: string;
      city: string;
      optional: string;
      chooseProvince: string;
      chooseCity: string;
      cityNeedProvince: string;
      pickProvince: string;
      pickCity: string;
      searchProvince: string;
      searchCity: string;
      provinceList: string;
      cityList: string;
      provinceCount: string;
      cityCount: string;
      noResult: string;
      leaveEmpty: string;
      clear: string;
    };
    zoneLabel: string;
    zoneHint: string;
    locationMapTitle: string;
    extraToggle: string;
    greetingSample: string;
    /** FX-05: register sapaan — nilai = ADDRESS_REGISTERS backend, jangan diterjemahkan. */
    registerLabel: string;
    registers: Record<'profesional' | 'netral' | 'bapak_ibu' | 'kak', { label: string; desc: string }>;
    registerHint: string;
    /** TRL-05: nomor WhatsApp admin — opsional, disimpan ternormalisasi ke profiles.phone. */
    phoneLabel: string;
    phoneOptional: string;
    phonePlaceholder: string;
    phoneHint: string;
    phoneInvalid: string;
    /** Bahasa default agen — disimpan ke agent_config.language, menentukan bahasa greeting. */
    languageLabel: string;
    languageHint: string;
    languageIdDesc: string;
    languageEnDesc: string;
    languageAutoNote: string;
  };
  /** Field jam operasional (hours-field.tsx) — dipakai langkah profil bisnis & basis pengetahuan. */
  hours: {
    open: string;
    close: string;
    zone: string;
    days: string;
    /** Urutan = DAY_NAMES di lib/business-hours.ts (Senin…Minggu); nilai tersimpan tetap Indonesia. */
    dayShort: string[];
    dayFull: string[];
    incomplete: string;
    segmentIncomplete: string;
    segmentRange: string;
    noDays: string;
    hoursMode: string;
    scheduled: string;
    always: string;
    hourUnit: string;
    minuteUnit: string;
    typeHint: string;
    sameTime: string;
    everyDay: string;
    weekdays: string;
    customDays: string;
    answerPreview: string;
  };
  persona: {
    accentId: string;
    accentEn: string;
    title: string;
    sub: string;
    listen: string;
    listening: string;
    selected: string;
    none: string;
    loadFailed: string;
    previewFailed: string;
    /** Badge saat persona tak mendukung bahasa default tenant — preview memakai native_locale. */
    fallbackTag: string;
    showAll: string;
    showRec: string;
    pickHint: string;
    required: string;
  };
  knowledge: {
    sections: { hours: string; services: string; booking: string; documents: string; label: string };
    serviceOptions: Record<'villa' | 'restaurant' | 'clinic' | 'retail' | 'properti' | 'logistik', string[]>;
    servicesAnswer: string;
    servicesEmpty: string;
    bookingAnswers: Record<'capture' | 'chat' | 'info', string>;
    basicTitle: string;
    hoursLabel: string;
    descLabel: string;
    descPlaceholder: string;
    descHint: string;
    servicesLabel: string;
    servicesPlaceholder: string;
    docsTitle: string;
    docsHint: string;
    titleLabel: string;
    titlePlaceholder: string;
    fileLabel: string;
    urlLabel: string;
    pasteLabel: string;
    pastePlaceholder: string;
    errNone: string;
    errFileTooLarge: string;
    errPasteTooLarge: string;
    errList: string;
    errUnreadable: string;
    uploading: string;
    processing: string;
    upload: string;
    listTitle: string;
    refresh: string;
    empty: string;
    /** {chunks} · {status} */
    docMeta: string;
    skip: string;
    softRequireWarning: string;
    optional: string;
    guideHoursTitle: string;
    guideServicesTitle: string;
    guideServicesNote: string;
    guideServicesAnswer: string;
    servicesExtraLabel: string;
    guideBookingTitle: string;
    guideBookingAnswer: string;
    bookingModes: Record<'capture' | 'chat' | 'info', { label: string; desc: string }>;
  };
  publish: {
    /** Strip ringkas (bukan kartu) — Bisnis · Template · Persona. */
    summaryTitle: string;
    summaryBiz: string;
    summaryTemplate: string;
    summaryVoice: string;
    summaryLanguage: string;
    /** TRL-03: tidak ada pemilih paket di onboarding — trial otomatis, paket dipilih
     *  nanti di /billing dari pemakaian nyata (docs/14 §1 baris 3b, 2026-09-23). */
    headline: string;
    sub: string;
    todayLabel: string;
    todayValue: string;
    /** Jam trial mulai saat nomor WhatsApp tersambung lewat Meta; tidak ada tagihan otomatis. */
    trialNote: string;
    trialDetailToggle: string;
    /** Tautan sekunder halus ke /billing (bukan pemilih paket). */
    seePlans: string;
    submit: string;
    submitting: string;
    toDashboard: string;
    /** key = kode kegagalan (status HTTP / pola detail backend), bukan teks mentah. */
    error: {
      activation: string;
      amountMismatch: string;
      sessionExpired: string;
      invalidPlan: string;
      queueFull: string;
      /** {pos} */
      queueFullPos: string;
      dockerFailed: string;
      dockerRetry: string;
      slugInvalid: string;
      paymentFailed: string;
      publishFailed: string;
      tenantMissing: string;
      /** FU01-A: server menolak publish — consent tak sah untuk versi berlaku (langkah 5). */
      consentStale: string;
      /** LF-084: Terbitkan diklik sebelum ketentuan dibaca sampai akhir dan dicentang. */
      consentMissing: string;
      /** Review 4 Nov: checkbox locked because the policy text could not be loaded. */
      consentPolicyUnavailable: string;
      /** FU01-A: server menolak provisioning — consent perlu diulang (langkah 6). */
      consentRequired: string;
    };
  };
  trial: {
    /** {remaining} */
    remaining: string;
    noPersona: string;
    limitReachedErr: string;
    stateTimeout: string;
    stateConnecting: string;
    stateConnected: string;
    stateEnded: string;
    /** Orb = tombol panggil (pola hero — temuan uji 20 Sep #3). */
    tapToTalk: string;
    tapToTalkAgain: string;
    mute: string;
    unmute: string;
    start: string;
    limitReached: string;
    hangup: string;
    maxDuration: string;
    emptyTitle: string;
    /** {remaining} */
    emptyHint: string;
    tryLabel: string;
    tryHours: string;
    tryServices: string;
    tryBooking: string;
  };
  whatsapp: {
    /** Banner "agen diterbitkan" — hanya tampil di langkah terakhir. */
    publishedStrong: string;
    publishedRest: string;
    /** D-24: langkah ini 100% Meta Embedded Signup — tidak ada QR. */
    title: string;
    lead: string;
    statusLabel: string;
    statusChecking: string;
    statusWaiting: string;
    statusConnected: string;
    statusUnavailable: string;
    successTitle: string;
    /** Body layar sukses; placeholder {name} = nama bisnis. */
    successBody: string;
    laterLink: string;
    whyTitle: string;
    why1: string;
    why2: string;
    why3: string;
  };
  /** CNS-04: gate persetujuan sebelum penautan kanal (langkah 6). Teks di antara `**` dirender <strong>.
   *  Copy ini = doc_version 'c1.0' di public.consents — ubah teks, naikkan versinya. */
  consent: {
    title: string;
    intro: string;
    s1Title: string; s1a: string; s1b: string;
    s2Title: string; s2a: string; s2b: string;
    s3Title: string; s3a: string; s3b: string; inboxTitle: string; inboxDisclosure: string;
    s4Title: string; s4a: string; s4b: string;
    s5Title: string; s5a: string; s5b: string; s5c: string; s5d: string; s5e: string; s5f: string;
    s6Title: string; s6a: string; s6b: string; s6c: string; s6d: string; s6note: string;
    s7Title: string; s7a: string; s7b: string; s7c: string;
    s8Title: string; s8a: string; s8b: string;
    s9Title: string; s9a: string;
    /** Penutup dipecah agar dua tautan asli (/terms, /privacy) bisa disisipkan. */
    closingPre: string; termsLink: string; closingMid: string; privacyLink: string; closingPost: string;
    scrollboxAria: string;
    scrollDown: string;
    /** 'Kemajuan membaca ketentuan' */
    readingProgress: string;
    /** petunjuk saat kotak centang masih terkunci */
    lockHintScroll: string;
    /** petunjuk saat kotak centang sudah bisa dicentang */
    lockHintReady: string;
    checkboxLabel: string;
    /** Galat simpan sekaligus ajakan retry — tombol utama yang jadi tombol coba lagi. */
    saveError: string;
    /** Label tombol baca-ulang metadata segar setelah persetujuan gagal. */
    reread: string;
  };
};

export const onboardingId: OnboardingDict = {
  connect: {
    title: 'Hubungkan WhatsApp',
    leadConsent: 'Tinjau ketentuan dan terbitkan draf sebelum menghubungkan WhatsApp.',
    leadMeta: 'Lanjutkan pendaftaran resmi Meta di bawah. Setelah tersambung, agen langsung menerima panggilan dan chat.',
    leadConnected: 'Nomor WhatsApp Anda sudah terhubung. Agen siap menerima panggilan.',
    loading: 'Memeriksa status koneksi…',
    noTenant: 'Belum ada bisnis untuk dihubungkan.',
    startSetup: 'Mulai dari nama bisnis',
    statusUnavailable: 'Tautan WhatsApp belum dapat diperiksa.',
    connectedTitle: 'WhatsApp telah tertaut',
    connectedBody: 'Periksa ketersediaan panggilan dan kredit dari dashboard.',
    chatOnly: 'Coexistence tertaut untuk chat. Panggilan AI tidak tersedia pada mode ini.',
    callingNotAvailable: 'WhatsApp Calling tidak tersedia untuk nomor ini.',
    callingEnabled: 'Calling diaktifkan di Meta. Anda bisa menguji agen dari dashboard.',
    openDashboard: 'Buka dashboard',
    stepsTitle: 'Yang akan terjadi',
    stepConsent: 'Anda menyetujui ketentuan dan menerbitkan agen',
    stepMeta: 'Hubungkan nomor lewat pendaftaran resmi Meta',
    stepDone: 'Agen mulai menerima panggilan',
    help: 'Pendaftaran Meta terputus di tengah jalan? Panduan per langkah tersedia.',
    helpLink: 'Panduan koneksi WhatsApp',
  },
  start: {
    setupTitle: 'Panggilan pelanggan, selalu ada yang menjawab.',
    setupFeatures: ['Uji coba {days} hari dengan {credits} kredit', 'Tanpa kartu kredit', 'Tanpa tagihan otomatis'],
    setupNote: 'Uji coba dimulai saat Anda menghubungkan nomor WhatsApp bisnis yang memenuhi syarat.',
    loadingDraft: 'Memuat pengaturan Anda…',
    draftUnavailable: 'Pengaturan Anda belum dapat dimuat.',
    draftMissing: 'Isi informasi bisnis untuk melanjutkan.',
    retry: 'Coba lagi',
    templateTitle: 'Pilih template agen',
    loadingTemplates: 'Memuat template…',
    templatesUnavailable: 'Template belum dapat dimuat.',
    templatesEmpty: 'Belum ada template yang tersedia.',
    templateIncludes: 'Isi draf ini',
    templateNeedLabels: {}, // Nama asli pada katalog alur berbahasa Indonesia.
    templatePhone: 'Nomor WhatsApp untuk notifikasi tim (wajib)',
    templatePhoneHelp: 'Pengiriman lewat WhatsApp memerlukan verifikasi dan izin terpisah. Nomor WhatsApp bisnis dihubungkan nanti lewat Meta.',
    templatePhoneRequired: 'Isi nomor WhatsApp tim untuk melanjutkan.',
    templatePhoneInvalid: 'Periksa nomor WhatsApp tim. Gunakan 08… untuk nomor Indonesia atau +kode negara untuk nomor internasional.',
    templateSavedWithNotes: 'Template tersimpan. Tinjau rincian otomasi ini.',
    templateContinue: 'Lanjut ke pilihan suara',
    voicesUnavailable: 'Pilihan suara belum dapat dimuat.',
    voicesEmpty: 'Katalog suara belum tersedia. Penyiapan bisnis tetap bisa dilanjutkan.',
    voiceLater: 'Atur suara nanti',
    previewQuestion: 'Contoh ucapan pelanggan',
    previewExample: 'Halo, bagaimana jam buka hari ini?',
    previewTry: 'Coba alur',
    previewSpeaker: 'Jawaban dari draf',
    previewError: 'Contoh alur belum dapat dimuat. Coba lagi atau lanjut ke persetujuan.',
    previewSkip: 'Lanjut tanpa uji',
    templateOptions: {
      receptionist: { name: 'Resepsionis', desc: 'Menjawab pertanyaan dan mencatat permintaan.' },
      support: { name: 'Layanan pelanggan', desc: 'Mencatat keluhan untuk ditangani staf.' },
      sales: { name: 'Penjualan', desc: 'Melayani calon pembeli dan mencatat minat.' },
      blank: { name: 'Mulai dari nol', desc: 'Atur sendiri tugas agen nanti.' },
    },
    step1: 'Langkah 1 dari 5',
    stepConsent: 'Langkah 5 dari 5',
    stepTemplate: 'Langkah 2 dari 5',
    businessTitle: 'Profil bisnis',
    businessLead: 'Agen memakai nama ini saat menyapa dan jenis bisnis untuk memilih alur awal.',
    changeLater: 'Bisa diubah kapan saja di Pengaturan.',
    next: 'Lanjut',
    saving: 'Menyimpan…',
    error: 'Belum bisa menyimpan. Periksa koneksi lalu coba lagi — draf Anda tidak hilang.',
    consentTitle: 'Persetujuan',
    consentLead: '',
    consentBack: 'Kembali',
    consentAgree: 'Setuju dan lanjut',
    consentAgreeTest: 'Setuju dan buka Uji Agen',
    consentSaving: 'Menyimpan persetujuan…',
    consentError: 'Persetujuan belum bisa disimpan. Periksa koneksi lalu coba lagi; Anda tidak akan melanjutkan tanpa bukti persetujuan.',
    step2: 'Langkah 3 dari 5',
    voiceTitle: 'Pilih suara agen',
    voiceLead: 'Dengarkan contoh untuk membantu Anda memilih.',
    back: 'Kembali',
    listen: 'Dengarkan',
    voiceRequired: 'Pilih satu suara dulu supaya agen punya suara saat menyapa.',
    previewFailed: 'Contoh suara belum bisa dimuat. Pilihan tetap bisa disimpan.',
    loadingVoices: 'Memuat pilihan suara…',
    showAll: 'Lihat semua suara',
    showFewer: 'Cukup tiga rekomendasi',
    step3: 'Langkah 4 dari 5',
    previewTitle: 'Coba alur agen Anda',
    previewLead: 'Coba alur draf dengan mengetik atau berbicara di browser.',
    consentAgreeVoice: 'Setuju dan kembali ke uji panggilan',
    previewCallAction: 'Coba panggilan',
    previewCallStart: 'Mulai panggilan',
    previewCallConsentLead: 'Baca dan setujui ketentuan untuk membuka uji suara.',
    previewCallPublishLead: 'Terbitkan agen draf bisnis Anda untuk uji suara di browser.',
    previewCallPublish: 'Terbitkan agen untuk uji',
    previewCallPublishError: 'Agen belum berhasil diterbitkan. Periksa pilihan suara, lalu coba lagi.',
    previewCallUnavailable: 'Uji panggilan belum tersedia. Coba lagi atau gunakan uji teks.',
  },
  nav: {
    saveNext: 'Simpan & Lanjut',
    tenantNotFound: 'Tenant tidak ditemukan',
    logout: 'Keluar',
    loggingOut: 'Keluar…',
    logoutFailed: 'Gagal keluar. Periksa koneksi lalu coba lagi. Draft yang sudah disimpan tetap tersedia.',
  },
  paymentReturn: {
    title: 'Status pembayaran',
    checking: 'Memeriksa pembayaran…',
    pending: 'Pembayaran belum terkonfirmasi. Batas waktu pada halaman pembayaran belum tentu berarti tagihan kedaluwarsa. Periksa lagi jika Anda sudah membayar.',
    paid: 'Pembayaran terverifikasi. Anda dapat melanjutkan pengaturan agen.',
    expired: 'Tagihan sudah kedaluwarsa. Jangan membayar tagihan ini. Jika dana sudah terpotong, hubungi bantuan dengan bukti pembayaran.',
    failed: 'Status pembayaran belum dapat diperiksa. Periksa koneksi lalu coba lagi. Jangan membayar ulang sebelum statusnya jelas.',
    denied: 'Tagihan tidak tersedia untuk akun ini atau sesi Anda berakhir. Masuk dengan akun yang membuat tagihan, lalu buka kembali tautan tagihan.',
    note: 'Pemeriksaan ini tidak membuat tagihan baru. Pengaturan, persetujuan, dan koneksi WhatsApp tetap perlu diselesaikan.',
    retry: 'Periksa lagi',
    continue: 'Lanjutkan pengaturan',
    support: 'Bantuan pembayaran (tab baru)',
  },
  business: {
    nameLabel: 'Nama bisnis',
    namePlaceholder: 'Contoh: Resto Jimbaran',
    nameRequired: 'Nama bisnis wajib diisi — ini yang akan disebut agen saat menyapa tamu.',
    verticalLabel: 'Jenis bisnis',
    verticalRequired: 'Pilih jenis bisnis untuk melanjutkan.',
    verticals: {
      villa: { label: 'Hotel / Villa / Homestay', desc: 'Reservasi menginap & pertanyaan tamu' },
      restaurant: { label: 'Restoran & Kafe', desc: 'Reservasi meja & info resto' },
      clinic: { label: 'Klinik & Spa', desc: 'Jadwal appointment & harga tindakan' },
      retail: { label: 'Retail & Toko', desc: 'Stok, status pesanan, & retur' },
      properti: { label: 'Properti & Agen', desc: 'Jadwal survei unit & kisaran harga' },
      logistik: { label: 'Logistik & Kurir', desc: 'Status kiriman & catat keluhan' },
    },
    flowNote: 'Alur panggilan mengikuti jenis bisnis yang Anda pilih — bisa diubah kapan saja di konfigurasi agen.',
    cityLabel: 'Kota / wilayah',
    cityPlaceholder: 'Contoh: Jimbaran, Bali',
    cityHint: 'Membantu agen menjawab pertanyaan lokasi & arah.',
    region: {
      province: 'Provinsi',
      city: 'Kota / Kab.',
      optional: 'Opsional',
      chooseProvince: 'Pilih provinsi',
      chooseCity: 'Pilih kota/kab.',
      cityNeedProvince: 'Pilih provinsi dulu',
      pickProvince: 'Pilih provinsi',
      pickCity: 'Pilih kota / kabupaten',
      searchProvince: 'Cari provinsi…',
      searchCity: 'Cari kota atau kabupaten…',
      provinceList: 'Daftar provinsi',
      cityList: 'Daftar kota / kabupaten',
      provinceCount: '{n} provinsi',
      cityCount: '{n} kota/kabupaten di {p}',
      noResult: 'Tidak ada hasil — coba kata lain.',
      leaveEmpty: 'Tidak diisi',
      clear: 'Hapus',
    },
    zoneLabel: 'Zona waktu',
    zoneHint: 'Mengikuti wilayah; bisa diubah manual dan tidak ditimpa otomatis.',
    locationMapTitle: 'Pratinjau peta lokasi bisnis',
    extraToggle: 'Atur sapaan & nomor admin',
    greetingSample: 'Contoh sapaan agen',
    registerLabel: 'Cara agen menyapa pelanggan',
    registers: {
      profesional: { label: 'Profesional', desc: 'Tanpa kata panggilan — "Ada yang bisa saya bantu?"' },
      netral: { label: 'Netral', desc: 'Tanpa sapaan, tanpa kata ganti orang' },
      bapak_ibu: { label: 'Pak / Bu', desc: 'Formal & santun — "Selamat malam, Pak!"' },
      kak: { label: 'Kak', desc: 'Ramah khas Indonesia — "Siap, Kak!"' },
    },
    registerHint: 'Dipakai agen sepanjang panggilan; bisa diubah kapan saja di konfigurasi agen.',
    phoneLabel: 'Nomor WhatsApp admin',
    phoneOptional: 'Opsional',
    phonePlaceholder: 'Contoh: 08123456789',
    phoneHint: 'Kami pakai untuk pengingat trial & bantuan. Bukan nomor yang dijawab agen, dan tidak untuk pemasaran pihak ketiga.',
    phoneInvalid: 'Nomor belum benar — isi angka saja, diawali 62 atau 0. Contoh: 08123456789.',
    languageLabel: 'Bahasa utama agen',
    languageHint: 'Agen menyapa dan menjawab dalam bahasa ini. Bisa diubah kapan saja di konfigurasi agen.',
    languageIdDesc: 'Agen menyapa & menjawab dalam Bahasa Indonesia.',
    languageEnDesc: 'Agen menyapa & menjawab dalam Bahasa Inggris.',
    languageAutoNote: 'Tenant lama memakai Otomatis — agen menyesuaikan bahasa penelepon.',
  },
  hours: {
    open: 'Jam buka',
    close: 'Jam tutup',
    zone: 'Zona waktu',
    days: 'Hari buka',
    dayShort: ['Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab', 'Min'],
    dayFull: ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu'],
    incomplete: 'Isi jam buka dan jam tutup agar agen bisa menyebutkannya.',
    segmentIncomplete: 'Isi jam dan menit.',
    segmentRange: 'Gunakan jam 00–23 dan menit 00–59.',
    noDays: 'Pilih minimal satu hari buka.',
    hoursMode: 'Pengaturan jam layanan',
    scheduled: 'Jam tertentu',
    always: '24 jam',
    hourUnit: 'jam',
    minuteUnit: 'menit',
    typeHint: 'Ketik jam dan menit · format 24 jam, contoh 14:30.',
    sameTime: 'Jam buka dan tutup sama. Pilih 24 jam atau ubah waktunya.',
    everyDay: 'Setiap hari',
    weekdays: 'Senin–Jumat',
    customDays: 'Pilih hari sendiri',
    answerPreview: 'Jawaban agen saat ditanya jam layanan',
  },
  persona: {
    accentId: 'Aksen Indonesia',
    accentEn: 'Aksen Inggris',
    title: 'Pilih persona agen Anda',
    sub: 'Dengarkan contohnya, lalu pilih yang paling cocok dengan bisnismu.',
    listen: 'Dengarkan',
    listening: 'Memuat…',
    selected: 'Dipilih',
    none: 'Belum ada persona aktif — agen memakai suara bawaan.',
    loadFailed: 'Daftar persona gagal dimuat — agen memakai suara bawaan.',
    previewFailed: 'Contoh suara gagal diputar — periksa koneksi lalu coba lagi.',
    fallbackTag: 'Contoh dalam bahasa bawaan',
    showAll: 'Lihat semua {n} persona',
    showRec: 'Hanya rekomendasi',
    required: 'Pilih satu persona untuk melanjutkan.',
    pickHint: 'Pilih satu persona. Pratinjau lewat tombol Dengarkan di tiap kartu.',
  },
  knowledge: {
    sections: { hours: 'Jam layanan', services: 'Layanan', booking: 'Pemesanan', documents: 'Dokumen', label: 'Bagian knowledge base' },
    serviceOptions: {
      villa: ['Wi-Fi', 'Kolam renang', 'Parkir', 'Sarapan', 'AC', 'Dapur'],
      restaurant: ['Makan di tempat', 'Bawa pulang', 'Pesan antar', 'Reservasi meja', 'Menu vegetarian', 'Parkir'],
      clinic: ['Konsultasi', 'Pemeriksaan', 'Janji temu', 'Perawatan', 'Kunjungan langsung', 'Pembayaran non-tunai'],
      retail: ['Belanja di toko', 'Pesan online', 'Pengiriman', 'Ambil di toko', 'Retur produk', 'Pembayaran non-tunai'],
      properti: ['Jual properti', 'Sewa properti', 'Jadwal survei', 'Konsultasi unit', 'Info harga', 'Pengelolaan properti'],
      logistik: ['Pengiriman lokal', 'Antar kota', 'Ambil paket', 'Pelacakan', 'Pengiriman bisnis', 'Catat keluhan'],
    },
    servicesAnswer: 'Layanan yang tersedia: {services}.',
    servicesEmpty: 'Informasi layanan belum ditambahkan. Tim kami dapat membantu menjelaskan rinciannya.',
    bookingAnswers: { capture: 'Saya bantu catat kebutuhan Anda. Tim kami akan menghubungi Anda untuk konfirmasi.', chat: 'Silakan lanjutkan pemesanan melalui chat WhatsApp bisnis ini. Tim kami akan membantu.', info: 'Saya bisa membantu menjelaskan informasi bisnis. Untuk pemesanan, silakan hubungi tim kami.' },
    basicTitle: 'Info dasar (opsional)',
    hoursLabel: 'Jam operasional',
    descLabel: 'Deskripsi singkat',
    descPlaceholder: '1–2 kalimat tentang bisnis Anda',
    descHint: 'Agen akan memakai gaya bahasa yang ramah saat menjelaskannya.',
    servicesLabel: 'Layanan / Produk',
    servicesPlaceholder: 'Deskripsikan layanan atau produk Anda',
    docsTitle: 'Dokumen knowledge',
    docsHint: 'Opsional · PDF, DOCX, TXT, MD atau HTML · maks. 10 MB. Dokumen yang diunggah tetap tersimpan saat dilewati.',
    titleLabel: 'Judul (opsional)',
    titlePlaceholder: 'Judul dokumen',
    fileLabel: 'File',
    urlLabel: 'URL',
    pasteLabel: 'Paste teks',
    pastePlaceholder: 'Tempel teks di sini',
    errNone: 'Isi file, URL, atau paste salah satu',
    errFileTooLarge: 'File terlalu besar (maks 10MB)',
    errPasteTooLarge: 'Paste terlalu besar (maks 10MB)',
    errList: 'Gagal memuat daftar dokumen',
    errUnreadable: 'Teks tidak dapat dibaca — kemungkinan PDF hasil scan/gambar atau berkas biner. Unggah PDF berbasis teks atau DOCX, tempel teksnya langsung, atau gunakan URL halaman web.',
    uploading: 'Mengunggah…',
    processing: 'Memproses dokumen… biasanya 10–30 detik.',
    upload: 'Upload',
    listTitle: 'Dokumen',
    refresh: 'Refresh',
    empty: 'Belum ada dokumen',
    docMeta: 'chunks: {chunks} · status: {status}',
    skip: 'Lewati — isi nanti di dashboard',
    softRequireWarning: 'Sebaiknya diisi agar agen tidak terdengar generik. Contoh: jam 08.00–21.00, deskripsi 1–2 kalimat, layanan utama.',
    optional: 'Opsional',
    guideHoursTitle: 'Kapan tim Anda melayani pelanggan?',
    guideServicesTitle: 'Pilih yang tersedia di bisnis Anda.',
    guideServicesNote: 'Boleh pilih beberapa, atau lanjutkan tanpa memilih.',
    guideServicesAnswer: 'Informasi yang akan digunakan agen',
    servicesExtraLabel: 'Layanan lain',
    guideBookingTitle: 'Saat pelanggan ingin memesan…',
    guideBookingAnswer: 'Contoh respons agen',
    bookingModes: {
      capture: { label: 'Catat permintaan', desc: 'Tim Anda yang mengonfirmasi.' },
      chat: { label: 'Arahkan ke chat WhatsApp', desc: 'Lanjutkan di nomor bisnis ini.' },
      info: { label: 'Jawab informasi saja', desc: 'Pemesanan ditangani tim Anda.' },
    },
  },
  publish: {
    summaryTitle: 'Agen Anda',
    summaryBiz: 'Bisnis',
    summaryTemplate: 'Alur',
    summaryVoice: 'Persona',
    summaryLanguage: 'Bahasa',
    headline: 'Terbitkan & sambungkan WhatsApp',
    sub: 'Setelah terbit, Anda menghubungkan nomor lewat pendaftaran resmi Meta.',
    todayLabel: 'Hari ini',
    todayValue: 'Rp 0 · trial 7 hari · 300 kredit',
    trialNote: 'Mulai saat WhatsApp tersambung. Tanpa tagihan otomatis.',
    trialDetailToggle: 'Detail trial',
    seePlans: 'Sudah yakin? Lihat paket',
    submit: 'Setuju & terbitkan agen',
    submitting: 'Menerbitkan…',
    toDashboard: 'Buka dashboard agen',
    error: {
      activation: 'Gagal aktivasi, hubungi support',
      amountMismatch: 'nominal tidak sesuai paket',
      sessionExpired: 'Sesi habis, silakan login kembali',
      invalidPlan: 'paket tidak valid',
      queueFull: 'Antrian penuh',
      queueFullPos: 'Antrian penuh (max 3), posisi #{pos}, coba lagi 2 jam',
      dockerFailed: 'Docker gagal',
      dockerRetry: 'Docker gagal, coba lagi',
      slugInvalid: 'slug tidak valid',
      paymentFailed: 'Pembayaran gagal, coba lagi',
      publishFailed: 'Publish gagal, coba lagi',
      tenantMissing: 'Tenant tidak ditemukan — ulangi dari langkah 2',
      consentStale: 'Ketentuan diperbarui atau persetujuan Anda belum tercatat. Baca ulang ketentuan di atas, lalu setujui lagi — agen belum diterbitkan.',
      consentMissing: 'Baca ketentuan di atas sampai akhir, lalu centang persetujuan untuk menerbitkan agen.',
      consentPolicyUnavailable: 'Ketentuan belum berhasil dimuat, jadi persetujuan belum bisa diberikan. Tekan "Coba lagi" di kotak persetujuan.',
      consentRequired: 'Persetujuan perlu diulang sebelum WhatsApp disambungkan. Kembali ke langkah sebelumnya, baca ulang ketentuan, lalu setujui lagi.',
    },
  },
  trial: {
    remaining: 'Sisa kesempatan: {remaining}/3',
    noPersona: 'Pilih persona dulu di langkah 3 — uji panggilan memakai persona terpilih.',
    limitReachedErr: 'Batas 3× trial tercapai',
    stateTimeout: 'Waktu habis',
    stateConnecting: 'Menghubungkan…',
    stateConnected: 'Terhubung',
    stateEnded: 'Panggilan berakhir',
    tapToTalk: 'Ketuk untuk memanggil agen',
    tapToTalkAgain: 'Ketuk untuk memanggil lagi',
    mute: 'Bisukan',
    unmute: 'Suarakan',
    start: 'Mulai panggilan uji',
    limitReached: 'Batas tercapai',
    hangup: 'Akhiri',
    maxDuration: 'Maks 1 menit per panggilan',
    emptyTitle: 'Belum ada percakapan',
    emptyHint:
      'Ketuk orb di atas, izinkan mikrofon saat diminta, lalu sapa agenmu. Maksimal 1 menit, sisa {remaining} kesempatan.',
    tryLabel: 'Yang bisa dicoba',
    tryHours: 'Tanya jam layanan',
    tryServices: 'Tanya layanan',
    tryBooking: 'Coba memesan',
  },
  whatsapp: {
    publishedStrong: 'Agen sudah terbit.',
    publishedRest: ' Hubungkan nomor WhatsApp bisnis untuk menuntaskan pengaturan.',
    title: 'Hubungkan nomor WhatsApp Anda',
    lead:
      'Anda akan diarahkan ke jendela resmi Meta untuk memilih akun WhatsApp Business, nomor, dan memberi izin yang diperlukan. Tidak ada QR dan tidak ada aplikasi tambahan — setelah Anda menekan Selesai di Meta, kami memeriksa izin dan status nomor dari Meta.',
    statusLabel: 'Status:',
    statusChecking: 'Memeriksa kesiapan pendaftaran Meta…',
    statusWaiting: 'Siap dimulai — pilih cara menghubungkan di bawah.',
    statusConnected: 'Nomor sudah tertaut ke Voice Now.',
    statusUnavailable: 'Pendaftaran resmi Meta belum tersedia di lingkungan ini. Hubungi tim bila Anda butuh menghubungkan nomor sekarang.',
    successTitle: 'WhatsApp berhasil terhubung!',
    successBody:
      'Nomor WhatsApp untuk {name} telah tertaut.',
    laterLink: 'Nanti saja — hubungkan dari dashboard',
    whyTitle: 'Yang perlu Anda tahu',
    why1: 'Ini jalur resmi WhatsApp Business Platform (Cloud API) lewat pendaftaran Meta — bukan WhatsApp Web.',
    why2: 'Pada mode Coexistence, aplikasi WhatsApp Business di HP tetap bisa dipakai, tetapi panggilan telepon AI tidak tersedia.',
    why3: 'Anda dapat memutus sambungan kapan saja dari Integrasi, atau lewat pengaturan Business Platform di aplikasi WhatsApp.',
  },
  consent: {
    title: 'Menyambungkan nomor WhatsApp Anda',
    intro:
      'Sebentar lagi Anda menghubungkan nomor WhatsApp bisnis Anda lewat pendaftaran resmi Meta (Embedded Signup), dan nomor itu akan tersambung ke Voice Now. Halaman ini menjelaskan apa persisnya yang terjadi setelah itu — apa yang agen lakukan, apa yang tidak pernah ia lakukan, apa yang kami simpan, dan apa yang tetap sepenuhnya berada di tangan Anda. Kami menulisnya panjang bukan untuk memperumit, melainkan karena Anda berhak tahu seluruhnya sebelum memutuskan, bukan sesudahnya.',
    s1Title: '1. Bagaimana nomor Anda tersambung',
    s1a:
      'Voice Now memakai jalur resmi WhatsApp Business Platform (Cloud API) melalui pendaftaran Meta: Anda memilih akun WhatsApp Business dan nomor, lalu memberi izin yang diperlukan. Pada mode **Coexistence**, aplikasi WhatsApp Business di HP tetap bisa dipakai seperti biasa — Anda tetap menerima dan membalas chat sendiri, dan riwayat percakapan tetap di aplikasi Anda. Pada mode **nomor khusus API**, nomor tersebut hanya dipakai Voice Now dan tidak bisa dibuka di aplikasi WhatsApp. Tidak ada nomor yang dipindahkan tanpa pilihan Anda.',
    s1b:
      'Kredensial penautan disimpan terenkripsi di server kami dan hanya dipakai oleh agen milik Anda sendiri. Tidak ada pelanggan lain yang memakai kredensial yang sama, dan token tidak pernah ditampilkan di antarmuka.',
    s2Title: '2. Yang dilakukan agen Anda',
    s2a:
      'Agen menjawab panggilan suara masuk ke nomor itu, lalu berbicara dengan penelepon sesuai persona, jam operasional, dan basis pengetahuan yang baru saja Anda susun. Ia mencatat pesanan, menjadwalkan janji, menampung keluhan, dan meneruskan hal yang di luar kemampuannya kepada staf Anda.',
    s2b:
      'AI Inbox juga dapat membalas chat masuk sesuai izin pada bagian berikut. Agen tidak memulai panggilan keluar atau menelepon balik siapa pun.',
    s3Title: '3. Yang tidak pernah dilakukan agen Anda',
    s3a:
      'Agen tidak memulai panggilan keluar atau menelepon balik. AI Inbox membalas pelanggan yang menghubungi bisnis Anda melalui chat. Pesan tindak lanjut tiket dari chat atau panggilan hanya dikirim setelah Anda atau staf Anda meninjau dan menyetujui draf satu per satu di dashboard. Semua pesan membutuhkan identitas penerima yang terverifikasi, fitur pengiriman yang diaktifkan, dan sesi WhatsApp yang tersambung. Aplikasi ini tidak mengirim pesan promosi ke nomor yang belum menghubungi bisnis Anda.',
    s3b:
      'Jalur resmi Cloud API memberi kemampuan kirim dan terima pesan yang lebih terbatas daripada aplikasi biasa. Batasan di atas ditegakkan oleh aplikasi: balasan otomatis mengikuti persetujuan AI Inbox Anda, sedangkan pesan quick action tiket memerlukan persetujuan staf untuk setiap draf.',
    inboxTitle: 'AI Inbox — balasan chat otomatis (izin gabungan)',
    inboxDisclosure:
      'AI Inbox adalah bagian Voice Now yang membantu membalas chat pelanggan di nomor WhatsApp resmi yang Anda hubungkan melalui WhatsApp Business Platform. Dengan persetujuan ini Anda mengizinkan Voice Now membaca pesan pelanggan Anda, termasuk foto, audio, atau dokumen yang didukung, dan mengirim balasan teks otomatis yang disusun dari knowledge base bisnis yang Anda terbitkan, tanpa persetujuan staf untuk setiap balasan. AI menjawab dalam bahasa pelanggan; bila jawaban tidak tersedia atau tidak aman, percakapan diteruskan ke staf dan tiket dapat dibuat. Staf dapat mengambil alih percakapan kapan saja dan mengembalikannya ke AI. Pesan quick action tiket tetap harus ditinjau dan disetujui staf satu per satu sebelum dikirim. AI Inbox aktif pada langganan berbayar yang berjalan; pada paket lain fitur ini tetap nonaktif. Isi dan riwayat yang diperlukan untuk inbox, tiket, dan audit dapat disimpan sesuai Kebijakan Privasi. Anda dapat mencabut izin AI Inbox kapan saja di Pengaturan bagian Inbox; pencabutan menghentikan balasan otomatis dan tidak memengaruhi layanan panggilan suara.',
    s4Title: '4. Kendali tetap di tangan Anda',
    s4a:
      'Anda dapat memutus sambungan kapan saja dari halaman Integrasi di dashboard, tanpa menghubungi kami dan tanpa menunggu persetujuan siapa pun. Pada mode Coexistence, Meta juga menyediakan pemutusan dari aplikasi WhatsApp Business (Pengaturan → Akun → Business Platform), dan nomor kembali dipakai seperti sebelum ada kami.',
    s4b:
      'Konfigurasi agen, basis pengetahuan, dan riwayat pesanan Anda tetap tersimpan, sehingga menyambungkan kembali nanti hanya butuh satu kali pendaftaran Meta lagi.',
    s5Title: '5. Hubungan kami dengan WhatsApp dan Meta',
    s5a:
      '**Voice Now adalah layanan independen di atas WhatsApp. Kami bukan mitra resmi Meta dan tidak berafiliasi dengan Meta.**',
    s5b:
      'Karena itu ada satu hal yang harus Anda ketahui dengan jelas: **Meta berhak meninjau atau membatasi nomor mana pun yang memakai WhatsApp Business Platform, dan kami tidak dapat menjaminnya tidak akan terjadi pada nomor Anda.** Kami tidak mengetahui kriteria internal Meta, dan tidak ada penyedia mana pun yang benar-benar mengetahuinya. Siapa pun yang menjanjikan kekebalan atas hal ini sedang menjanjikan sesuatu yang tidak dia kuasai.',
    s5c:
      'Yang bisa kami lakukan ada dua: bersiap bila hal itu terjadi, dan membangun jalur resmi agar suatu hari pertanyaan ini tidak lagi relevan.',
    s5d:
      '**Bila nomor Anda ditinjau atau dibatasi, berlaku Komitmen Pemulihan kami:** kami membantu Anda berpindah ke nomor cadangan dengan cepat, memindahkan seluruh konfigurasi agen dan basis pengetahuan Anda ke nomor baru itu, dan memberikan panduan pengumuman ulang agar pelanggan Anda tahu ke mana harus menelepon. Pesanan dan data Anda ikut berpindah, tidak ada yang dimulai dari nol.',
    s5e:
      'Karena keputusan ini sepenuhnya berada di tangan Meta dan di luar kendali kami, **peninjauan atau pembatasan oleh WhatsApp tidak menjadi dasar pengembalian dana.** Sebagai gantinya Anda mendapat pemulihan di atas.',
    s5f:
      'Kami menyarankan satu langkah pencegahan sederhana: gunakan nomor WhatsApp Business khusus untuk bisnis Anda, bukan nomor pribadi yang Anda pakai sehari-hari.',
    s6Title: '6. Dua cara menghubungkan nomor',
    s6a:
      '**Nomor khusus API:** nomor dipakai sepenuhnya oleh Voice Now lewat WhatsApp Cloud API, dan sejak saat itu nomor tersebut tidak bisa dibuka di aplikasi WhatsApp. Panggilan telepon AI tersedia pada mode ini setelah nomor memenuhi kelayakan Meta.',
    s6b:
      '**Coexistence:** aplikasi WhatsApp Business di HP tetap bisa dipakai bersama Cloud API pada satu nomor. Anda tetap bisa membalas chat dari ponsel, tetapi **panggilan telepon AI tidak tersedia untuk nomor ini.** Mode ini memerlukan aplikasi WhatsApp Business versi 2.24.17 atau lebih baru.',
    s6c:
      'Pilihan itu Anda tentukan sendiri saat menghubungkan nomor, dan halaman berikutnya menjelaskan konsekuensinya sebelum jendela Meta terbuka. Kami tidak memindahkan nomor Anda tanpa persetujuan Anda, dan tidak ada nomor yang dipaksa bermigrasi.',
    s6d:
      'Ketersediaan panggilan dan chat tetap mengikuti kelayakan nomor dan pengaturan di Meta. Meta juga berhak meninjau atau membatasi nomor sesuai kebijakannya.',
    s6note:
      'Keterangan mengenai Cloud API dan mode coexistence di atas mengacu pada dokumentasi resmi WhatsApp Business Platform dari Meta, terakhir kami periksa 28 November 2026.',
    s7Title: '7. Data penelepon Anda',
    s7a:
      'Dari setiap panggilan, kami menyimpan nomor penelepon, waktu dan durasi panggilan, serta detail yang penelepon sebutkan sendiri — misalnya nama, tanggal pemesanan, jumlah orang, atau isi keluhan. Data itu muncul di dashboard Anda sebagai pesanan dan tiket.',
    s7b:
      '**Kami tidak merekam suara panggilan, dan kami tidak menyimpan transkrip percakapan.** Suara diproses sesaat untuk menghasilkan jawaban, lalu tidak disimpan.',
    s7c:
      'Perlu Anda ketahui: atas data pelanggan Anda, **Andalah pengendalinya dan kami hanya pemrosesnya.** Konsekuensinya, kewajiban terhadap penelepon berada pada Anda. Agen Anda berbicara dengan suara yang terdengar alami dan personanya Anda yang menentukan, sehingga sebagian penelepon mungkin tidak menyadari sedang berbicara dengan asisten otomatis. Menyampaikan hal itu kepada penelepon Anda — lewat sapaan agen, pengumuman, atau cara lain yang Anda pilih — adalah tanggung jawab Anda, dan di banyak keadaan juga kewajiban hukum Anda. Kami menyediakan kolom sapaan yang bisa Anda ubah kapan saja untuk keperluan ini.',
    s8Title: '8. Masa percobaan dan tagihan',
    s8a:
      'Hari ini Anda tidak membayar apa pun. Masa percobaan berjalan **7 hari dengan 300 kredit** — setara hingga 15 menit telepon atau 300 balasan chat AI, bebas campur — dihitung sejak nomor WhatsApp berhasil tersambung, bukan sejak Anda mendaftar. Trial berlaku 1× per nomor WhatsApp.',
    s8b:
      '**Kami tidak menerbitkan tagihan otomatis.** Tidak ada kartu yang tersimpan dan tidak ada yang terdebet dengan sendirinya. Saat masa percobaan berakhir atau kuota habis, Anda memilih sendiri paketnya dari halaman Tagihan, dengan angka pemakaian Anda sendiri sebagai dasar. Bila Anda memilih untuk tidak melanjutkan, agen berhenti menjawab setelah masa tenggang yang berlaku. Tiket dan metadata panggilan disimpan selama akun Anda aktif dan dihapus paling lambat 30 hari setelah permintaan penghapusan terverifikasi. Salinan di server layanan yang berhenti disimpan 30 hari agar dapat dipulihkan atas permintaan, lalu dihapus. Salinan dan catatannya mengikuti Kebijakan Privasi Pasal 6: snapshot 30 hari sejak dibuat; catatan penghapusan minimal 37 hari, dan lebih lama bila cadangan atau pemutaran ulang masih membutuhkannya; log teknis 14 hari. Catatan tagihan dan bukti persetujuan dikecualikan dari penghapusan umum.',
    s9Title: '9. Penghentian layanan',
    s9a:
      'Kami dapat menangguhkan layanan bila mendeteksi penyalahgunaan, pelanggaran hukum, atau risiko keamanan yang membahayakan platform. Di luar keadaan itu, layanan berjalan selama langganan Anda aktif.',
    closingPre: 'Ketentuan lengkap ada di ',
    termsLink: 'Syarat Layanan',
    closingMid: ' dan ',
    privacyLink: 'Kebijakan Privasi',
    closingPost: '. Bila ada yang ingin Anda tanyakan lebih dulu, tim kami siap dihubungi sebelum Anda melanjutkan.',
    scrollboxAria: 'Ketentuan menyambungkan nomor WhatsApp — gulir sampai akhir untuk melanjutkan',
    readingProgress: 'Kemajuan membaca ketentuan',
    lockHintScroll: 'Gulir ketentuan di atas sampai bagian terakhir untuk mengaktifkan kotak ini.',
    lockHintReady: 'Terima kasih — centang kotak di samping untuk menyetujui.',
    scrollDown: '↓ Lanjut ke bawah',
    checkboxLabel:
      'Saya telah membaca dan menyetujui ketentuan di atas',
    saveError: 'Persetujuan gagal disimpan. Coba lagi — agen baru bisa diterbitkan setelah persetujuan tercatat.',
    reread: 'Baca ulang',
  },
};
