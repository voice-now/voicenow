/** Kamus admin — VP-06 halaman /admin/personas + pemilih persona di /admin/demo.
 *  ID adalah sumber copy; tipe di file ini yang dijaga parity-nya oleh admin.en.ts. */
export type AdminDict = {
  personas: {
    title: string;
    sub: string;
    createBtn: string;
    editBtn: string;
    loading: string;
    loadFailed: string;
    emptyTitle: string;
    emptyHint: string;
    activeLabel: string;
    inactiveLabel: string;
    activeAria: string;
    sortLabel: string;
    speedLabel: string;
    emotionLabel: string;
    voiceLabel: string;
    previewBtn: string;
    previewLoading: string;
    previewFailed: string;
    previewOk: string;
    deleteBtn: string;
    deleteConfirmTitle: string;
    /** {name} = nama persona */
    deleteConfirmBody: string;
    deleteImpact: string;
    deleteImpactDemo: string;
    deleteImpactNone: string;
    deleteUsedHint: string;
    deleteDeactivateHint: string;
    deleteConfirmYes: string;
    deleteConfirmNo: string;
    defaultBadge: string;
    deleteDefaultHint: string;
    deleteSuccess: string;
    deleteFailed: string;
    deleteDisabled: string;
    formTitleCreate: string;
    formTitleEdit: string;
    fieldName: string;
    fieldNamePh: string;
    fieldSlug: string;
    fieldSlugPh: string;
    fieldSlugHelp: string;
    fieldDescription: string;
    fieldDescriptionPh: string;
    fieldVoice: string;
    voiceCuratedPh: string;
    voiceManualOption: string;
    voiceManualPh: string;
    fieldEngine: string;
    providerActive: string;
    providerActiveHelp: string;
    fieldGender: string;
    genderFemale: string;
    genderMale: string;
    fieldNativeLocale: string;
    localeId: string;
    localeEn: string;
    fieldLanguages: string;
    languagesHelp: string;
    qualityNative: string;
    qualityAccented: string;
    fieldSpeed: string;
    speedHelp: string;
    fieldVolume: string;
    volumeHelp: string;
    fieldPitch: string;
    fieldEmotion: string;
    emotionNeutral: string;
    emotionCalm: string;
    emotionContent: string;
    emotionScared: string;
    emotionHappy: string;
    emotionSad: string;
    emotionAngry: string;
    emotionFearful: string;
    emotionDisgusted: string;
    emotionSurprised: string;
    fieldActive: string;
    activeHelp: string;
    fieldSortOrder: string;
    avatarTitle: string;
    avatarHelp: string;
    avatarSaved: string;
    avatarNoChoice: string;
    avatarChooseBtn: string;
    avatarChangeBtn: string;
    avatarDialogTitle: string;
    avatarLoading: string;
    avatarLoadFailed: string;
    avatarRetry: string;
    avatarClear: string;
    avatarPreviewLabel: string;
    saveBtn: string;
    savingBtn: string;
    cancelBtn: string;
    createSuccess: string;
    updateSuccess: string;
    saveFailed: string;
    errNameRequired: string;
    errVoiceRequired: string;
    errLanguageRequired: string;
    /** {min} {max} = angka rentang */
    errSpeedRange: string;
    genderBadgeFemale: string;
    genderBadgeMale: string;
    nativeBadge: string;
    /** {quality} = label quality terkamus */
    langBadge: string;
    omni: {
      tabLegacy: string;
      tabOmni: string;
      sub: string;
      listenTitle: string;
      voiceLabel: string;
      langLabel: string;
      textLabel: string;
      textPh: string;
      textHelp: string;
      listenBtn: string;
      playing: string;
      previewFailed: string;
      presetTitle: string;
      presetAlt: string;
      usePreset: string;
      catalogTitle: string;
      listenId: string;
      listenEn: string;
      male: string;
      female: string;
      selected: string;
      engineLabel: string;
      filterLabel: string;
      filterAll: string;
      filterActive: string;
      filterOmni: string;
      downloadBtn: string;
      downloadId: string;
      downloadEn: string;
      engineError: string;
      formVoiceHelp: string;
      formNoPitch: string;
      formEmotionLocked: string;
    };
  };
  demo: {
    personaSection: string;
    personaLabel: string;
    personaPh: string;
    personaHelp: string;
    personaUnavailable: string;
  };
  tenants: {
    title: string;
    sub: string;
    searchPh: string;
    statusLabel: string;
    verticalLabel: string;
    sortLabel: string;
    statusAll: string;
    verticalAll: string;
    sortNewest: string;
    sortName: string;
    sortMinutes: string;
    sortStatus: string;
    sortVertical: string;
    orderAsc: string;
    orderDesc: string;
    showTest: string;
    testBadge: string;
    /** {n} = jumlah indikasi uji yang disembunyikan */
    testHiddenSuffix: string;
    clearFilters: string;
    exportAll: string;
    /** {n} = jumlah bisnis terpilih */
    exportSelected: string;
    exportFailed: string;
    /** {n} = jumlah bisnis terpilih */
    selectedCount: string;
    clearSelection: string;
    /** {shown} {total} = angka hasil filter dan total cocok */
    countLine: string;
    selectPage: string;
    loading: string;
    loadFailed: string;
    emptyTitle: string;
    emptyHint: string;
    filterEmptyTitle: string;
    filterEmptyHint: string;
    pageInfo: string;
    prevPage: string;
    nextPage: string;
    colBusiness: string;
    colVertical: string;
    colStatus: string;
    colPlan: string;
    colMinutes: string;
    colJoined: string;
    detailBack: string;
    detailLoading: string;
    detailLoadFailed: string;
    detailNotFound: string;
    secSubscriptions: string;
    secInvoices: string;
    secUsage: string;
    secContainers: string;
    secDiagnostics: string;
    invoiceReadonlyHint: string;
    unknownLabel: string;
    quotaUnknown: string;
    contactUnknown: string;
    readinessUnknown: string;
    totalMinutes: string;
    minutes30d: string;
    copyId: string;
    copied: string;
    emptySubs: string;
    emptyInvoices: string;
    emptyContainers: string;
    colPeriod: string;
    colAmount: string;
    colKind: string;
    colPaid: string;
    colContainer: string;
    colState: string;
    colPort: string;
    colHeartbeat: string;
    /** Sakelar operator: hentikan AI Inbox untuk satu bisnis (tenant_admin_flags). Pemilik tidak melihatnya. */
    aiInbox: {
      title: string;
      effect: string;
      owner: string;
      loading: string;
      loadFailed: string;
      stopped: string;
      notStopped: string;
      /** {reason} = alasan yang dicatat operator */
      reasonShown: string;
      noReason: string;
      switchLabel: string;
      saving: string;
      saveFailed: string;
      /** {name} = nama bisnis */
      confirmTitle: string;
      confirmDesc: string;
      reasonLabel: string;
      reasonHelp: string;
      confirmSubmit: string;
      stoppedToast: string;
      resumedToast: string;
    };
  };
  traffic: {
    title: string;
    subtitle: string;
    loading: string;
    loadFailed: string;
    empty: string;
    filter7d: string;
    filter30d: string;
    exportCsv: string;
    exportFailed: string;
    cardSessions: string;
    cardCompleted: string;
    cardAvgDuration: string;
    cardAvgTurns: string;
    cardPageViews: string;
    cardConversion: string;
    cardConversionHint: string;
    periodNote: string;
    searchPh: string;
    searchLabel: string;
    ctxLabel: string;
    ctxAll: string;
    deviceLabel: string;
    deviceAll: string;
    statusLabel: string;
    advFilters: string;
    advFiltersActive: string;
    clearFilters: string;
    exportNote: string;
    exportTruncated: string;
    detailTurns: string;
    detailNoTurns: string;
    detailNoAudio: string;
    detailClose: string;
    filterEmptyTitle: string;
    filterEmptyHint: string;
    seconds: string;
    funnelTitle: string;
    funnelLanding: string;
    funnelDemo: string;
    funnel30s: string;
    dailyTitle: string;
    dailyLegendPv: string;
    dailyLegendDemo: string;
    dailyTableToggle: string;
    dailyColDate: string;
    dailyColPv: string;
    dailyColDemo: string;
    dailyColCompleted: string;
    dailyCaption: string;
    chartMetricLabel: string;
    chartMetricPv: string;
    chartMetricDemo: string;
    chartMetricCompleted: string;
    chartAria: string;
    topPagesTitle: string;
    topPagesViews: string;
    topPagesUniques: string;
    sessionsTitle: string;
    colTime: string;
    colContext: string;
    colDevice: string;
    colTurns: string;
    colDuration: string;
    colStatus: string;
    statusActive: string;
    statusEnded: string;
    statusError: string;
    filterAllStatus: string;
    prevPage: string;
    nextPage: string;
    pageInfo: string;
    detailTitle: string;
    detailBack: string;
    detailEvents: string;
    transcriptUser: string;
    transcriptAgent: string;
    contextHero: string;
    contextPricing: string;
    contextLanguage: string;
    contextUseCase: string;
    deviceDesktop: string;
    deviceMobile: string;
    deviceTablet: string;
    deviceUnknown: string;
  };
};

export const adminId: AdminDict = {
  personas: {
    title: 'Persona Suara',
    sub: 'Kelola paket suara agen — voice, kecepatan, emosi, dan bahasa yang dikuasai. Persona aktif muncul di pemilih suara tenant.',
    createBtn: 'Tambah Persona',
    editBtn: 'Edit',
    loading: 'Memuat persona…',
    loadFailed: 'Gagal memuat persona — periksa koneksi lalu muat ulang.',
    emptyTitle: 'Belum ada persona',
    emptyHint: 'Tambah persona pertama agar bisa dipilih bisnis sebagai suara agennya.',
    activeLabel: 'Aktif',
    inactiveLabel: 'Nonaktif',
    activeAria: 'Status aktif persona',
    sortLabel: 'Urutan',
    speedLabel: 'Kecepatan',
    emotionLabel: 'Emosi',
    voiceLabel: 'Voice',
    previewBtn: 'Dengarkan',
    previewLoading: 'Memuat…',
    previewFailed: 'Pratinjau gagal dimuat',
    previewOk: 'Pratinjau diputar',
    deleteBtn: 'Hapus',
    deleteConfirmTitle: 'Hapus persona ini?',
    // Putusan owner 1 Nov 2026 (Opsi C + hard-delete ber-guard): hapus berhasil
    // utk persona tak terpakai; yang dipakai/default ditolak (409/422).
    deleteConfirmBody: 'Menghapus permanen persona "{name}" dari katalog. Persona yang masih dipakai bisnis, demo global, atau default locale tidak bisa dihapus — nonaktifkan saja.',
    /** {n} = jumlah bisnis, {draft}/{pub} = split draft/published, {demo} = penanda demo global */
    deleteImpact: 'Dipakai {n} bisnis (draft {draft}, terbit {pub}{demo}).',
    deleteImpactDemo: ', demo global',
    deleteImpactNone: 'Tidak dipakai bisnis mana pun.',
    deleteUsedHint: 'Server menolak hapus (409) selama masih dipakai. Nonaktifkan dulu bila perlu — ID/config bisnis tidak direset.',
    deleteDeactivateHint: 'Menonaktifkan butuh konfirmasi dampak di atas; pilihan persona tersimpan di tiap bisnis tetap apa adanya.',
    deleteConfirmYes: 'Hapus permanen',
    deleteConfirmNo: 'Batal',
    defaultBadge: 'Bawaan',
    deleteDefaultHint: 'Persona ini fallback default sistem untuk satu bahasa — server menolak penghapusannya (422).',
    deleteSuccess: 'Persona dihapus.',
    deleteFailed: 'Gagal menghapus persona.',
    deleteDisabled: 'Hapus permanen dinonaktifkan (409): referensi lintas-store tidak bisa dikoordinasikan atomik, jadi server menolak agar tidak ada pointer yatim. Gunakan Nonaktifkan — persona keluar dari pemilihan baru, identitas terbit yang memakainya tetap.',
    formTitleCreate: 'Tambah Persona',
    formTitleEdit: 'Edit Persona',
    fieldName: 'Nama',
    fieldNamePh: 'Sari — Tenang & Profesional',
    fieldSlug: 'Slug',
    fieldSlugPh: 'sari-tenang-id',
    fieldSlugHelp: 'Identitas unik, huruf kecil dan tanda hubung.',
    fieldDescription: 'Deskripsi',
    fieldDescriptionPh: 'Nada tenang dan profesional untuk layanan formal.',
    fieldVoice: 'Suara (voice ID)',
    voiceCuratedPh: 'Pilih dari daftar kurasi…',
    voiceManualOption: 'Masukkan manual…',
    voiceManualPh: 'Jennifer',
    fieldEngine: 'Mesin suara',
    providerActive: 'Mesin suara aktif',
    providerActiveHelp: 'Hanya persona dari mesin ini yang ditawarkan saat pengguna memilih suara. Daftar di bawah tetap menampilkan semua persona agar bisa dikelola. Tenant yang sudah memakai persona mesin lain tidak berubah suaranya.',
    fieldGender: 'Gender',
    genderFemale: 'Perempuan',
    genderMale: 'Laki-laki',
    fieldNativeLocale: 'Bahasa utama',
    localeId: 'Indonesia',
    localeEn: 'Inggris',
    fieldLanguages: 'Bahasa yang dikuasai',
    languagesHelp: 'Centang bahasa yang diucapkan persona, lalu tentukan kualitas aksennya.',
    qualityNative: 'Native',
    qualityAccented: 'Beraksen',
    fieldSpeed: 'Kecepatan bicara',
    speedHelp: '0,5 (lambat) – 2,0 (cepat). Default 1,0.',
    fieldVolume: 'Volume',
    volumeHelp: '0,5 – 2,0. Default 1,2.',
    fieldPitch: 'Pitch',
    fieldEmotion: 'Emosi dasar',
    emotionNeutral: 'Netral',
    emotionHappy: 'Ceria',
    emotionSad: 'Sendu',
    emotionAngry: 'Marah',
    emotionFearful: 'Takut',
    emotionDisgusted: 'Jijik',
    emotionSurprised: 'Kaget',
    emotionCalm: 'Tenang',
    emotionContent: 'Puas',
    emotionScared: 'Takut',
    fieldActive: 'Persona aktif',
    activeHelp: 'Persona aktif tampil di pemilih suara untuk semua bisnis.',
    fieldSortOrder: 'Urutan tampil',
    avatarTitle: 'Tampilan persona',
    avatarHelp: 'Ikon vektor yang tampil di kartu persona. Pilihan tersimpan saat Anda menekan Simpan persona.',
    avatarSaved: 'Avatar tersimpan',
    avatarNoChoice: 'Belum ada pilihan — memakai ikon netral.',
    avatarChooseBtn: 'Pilih avatar',
    avatarChangeBtn: 'Ubah avatar',
    avatarDialogTitle: 'Pilih tampilan persona',
    avatarLoading: 'Memuat galeri avatar…',
    avatarLoadFailed: 'Galeri avatar gagal dimuat — periksa koneksi lalu coba lagi.',
    avatarRetry: 'Muat ulang',
    avatarClear: 'Hapus pilihan (pakai ikon netral)',
    avatarPreviewLabel: 'Pratinjau kartu',
    saveBtn: 'Simpan Persona',
    savingBtn: 'Menyimpan…',
    cancelBtn: 'Batal',
    createSuccess: 'Persona berhasil dibuat.',
    updateSuccess: 'Persona berhasil diperbarui.',
    saveFailed: 'Gagal menyimpan persona.',
    errNameRequired: 'Nama wajib diisi.',
    errVoiceRequired: 'Voice ID wajib diisi — pilih dari daftar atau masukkan manual.',
    errLanguageRequired: 'Pilih minimal satu bahasa yang dikuasai.',
    errSpeedRange: 'Kecepatan harus antara {min} dan {max}.',
    genderBadgeFemale: 'Perempuan',
    genderBadgeMale: 'Laki-laki',
    nativeBadge: 'Bahasa utama',
    langBadge: '{quality}',
    omni: {
      tabLegacy: 'Persona',
      tabOmni: 'Qwen Omni',
      sub: 'Semua suara mendukung Indonesia + Inggris (+27 bahasa). Bahasa natif hanya warna bawaan, bukan batasan — dengarkan tone tiap suara dalam ID maupun EN.',
      listenTitle: 'Uji-dengar suara',
      voiceLabel: 'Suara',
      langLabel: 'Bahasa uji',
      textLabel: 'Teks kustom (opsional)',
      textPh: 'Tulis kalimat yang ingin diucapkan…',
      textHelp: 'Kosongkan untuk memakai sapaan baku. Maks 280 karakter.',
      listenBtn: 'Dengarkan',
      playing: 'Memutar…',
      previewFailed: 'Gagal memutar pratinjau',
      presetTitle: 'Preset per vertikal',
      presetAlt: 'Alternatif EN',
      usePreset: 'Pakai suara ini',
      catalogTitle: 'Katalog suara',
      listenId: 'Dengar ID',
      listenEn: 'Dengar EN',
      male: 'Pria',
      female: 'Wanita',
      selected: 'Dipilih',
      engineLabel: 'Qwen Omni',
      filterLabel: 'Filter tampilan',
      filterAll: 'Semua',
      filterActive: 'Aktif',
      filterOmni: 'Omni',
      downloadBtn: 'Unduh',
      downloadId: 'Unduh ID',
      downloadEn: 'Unduh EN',
      engineError: 'Mesin Omni gagal memuat pratinjau — periksa kunci Omni lalu coba lagi.',
      formVoiceHelp: 'Suara diambil dari katalog Qwen. Pitch tidak tersedia di Omni.',
      formNoPitch: 'Pitch tidak tersedia untuk mesin Omni.',
      formEmotionLocked: 'Emosi terkunci Netral untuk mesin Omni.',
    },
  },
  traffic: {
    title: 'Traffic Demo',
    subtitle: 'Interaksi pengunjung dengan demo voice agent & funnel dari landing page.',
    loading: 'Memuat data traffic…',
    loadFailed: 'Gagal memuat data traffic.',
    empty: 'Belum ada data demo di periode ini.',
    filter7d: '7 hari',
    filter30d: '30 hari',
    exportCsv: 'Ekspor CSV',
    exportFailed: 'Gagal mengunduh CSV.',
    cardSessions: 'Sesi demo',
    cardCompleted: 'Sesi selesai',
    cardAvgDuration: 'Durasi rata-rata',
    cardAvgTurns: 'Giliran bicara rata-rata',
    cardPageViews: 'Kunjungan halaman',
    cardConversion: 'Konversi kunjungan → demo',
    cardConversionHint: 'Rasio percobaan demo atas sesi kunjungan unik (status filter tidak berlaku untuk kunjungan; dapat melebihi 100%). Bukan funnel pendaftaran.',
    periodNote: 'Periode {start}–{end} WIB · {days} hari kalender',
    searchPh: 'Cari ID, konteks, atau isi percakapan…',
    searchLabel: 'Cari sesi atau percakapan',
    ctxLabel: 'Konteks',
    ctxAll: 'Semua konteks',
    deviceLabel: 'Perangkat',
    deviceAll: 'Semua perangkat',
    statusLabel: 'Hasil demo',
    advFilters: 'Filter konteks, perangkat & hasil',
    advFiltersActive: 'Filter konteks, perangkat & hasil · {n} aktif',
    clearFilters: 'Hapus filter',
    exportNote: 'CSV mencakup seluruh {n} sesi hasil filter (bukan halaman aktif).',
    exportTruncated: 'Ekspor terpotong: {shown} dari {total} baris — persempit filter.',
    detailTurns: 'Transkrip teks demo yang disetujui',
    detailNoTurns: 'Tidak ada giliran percakapan tersimpan untuk sesi ini.',
    detailNoAudio: 'Teks demo disimpan sesuai persetujuan dan masa retensi. Audio tidak direkam.',
    detailClose: 'Tutup detail',
    filterEmptyTitle: 'Tidak ada sesi yang cocok',
    filterEmptyHint: 'Ubah periode atau hapus filter untuk melihat sesi lain — ini bukan berarti database kosong.',
    seconds: 'dtk',
    funnelTitle: 'Funnel kunjungan → demo',
    funnelLanding: 'Kunjungan (sesi unik)',
    funnelDemo: 'Mulai demo',
    funnel30s: 'Demo ≥ 30 detik',
    dailyTitle: 'Tren harian',
    dailyLegendPv: 'Kunjungan',
    dailyLegendDemo: 'Demo dimulai',
    dailyTableToggle: 'Lihat data per hari',
    dailyColDate: 'Tanggal',
    dailyColPv: 'Kunjungan',
    dailyColDemo: 'Percobaan demo',
    dailyColCompleted: 'Demo selesai',
    dailyCaption: 'Data grafik dan ringkasan memakai filter yang sama.',
    chartMetricLabel: 'Data grafik',
    chartMetricPv: 'Kunjungan',
    chartMetricDemo: 'Percobaan demo',
    chartMetricCompleted: 'Demo selesai',
    chartAria: '{title}, {start} sampai {end}. Skala mulai dari nol. Data rinci tersedia di tabel per hari.',
    topPagesTitle: 'Halaman teratas',
    topPagesViews: 'kunjungan',
    topPagesUniques: 'sesi unik',
    sessionsTitle: 'Sesi demo',
    colTime: 'Waktu',
    colContext: 'Konteks',
    colDevice: 'Perangkat',
    colTurns: 'Giliran',
    colDuration: 'Durasi',
    colStatus: 'Status',
    statusActive: 'aktif',
    statusEnded: 'selesai',
    statusError: 'error',
    filterAllStatus: 'Semua status',
    prevPage: 'Sebelumnya',
    nextPage: 'Berikutnya',
    pageInfo: 'Halaman {page} dari {total}',
    detailTitle: 'Detail sesi',
    detailBack: 'Kembali',
    detailEvents: 'Alur interaksi',
    transcriptUser: 'Pengunjung',
    transcriptAgent: 'Agen AI',
    contextHero: 'Beranda',
    contextPricing: 'Harga',
    contextLanguage: 'Bahasa',
    contextUseCase: 'Use case',
    deviceDesktop: 'Desktop',
    deviceMobile: 'Mobile',
    deviceTablet: 'Tablet',
    deviceUnknown: 'Tidak dikenal',
  },
  demo: {
    personaSection: 'Persona (Suara Demo)',
    personaLabel: 'Persona',
    personaPh: 'Pilih persona…',
    personaHelp: 'Suara demo memakai voice & tuning dari persona ini — satu persona untuk semua bahasa; boost id/en berpindah otomatis mengikuti bahasa panggilan.',
    personaUnavailable: 'Katalog persona belum tersedia (server mungkin belum termigrasi) — pilihan suara dinonaktifkan, sapaan & persona tetap bisa disimpan.',
  },
  tenants: {
    title: 'Bisnis Pelanggan',
    sub: 'Daftar bisnis, status layanan, dan detail langganan. Cari menurut nama; status dan jenis bisnis dari server.',
    searchPh: 'Cari nama bisnis…',
    statusLabel: 'Status bisnis',
    verticalLabel: 'Jenis bisnis',
    sortLabel: 'Urutkan',
    statusAll: 'Semua status',
    verticalAll: 'Semua jenis',
    sortNewest: 'Terbaru bergabung',
    sortName: 'Nama A–Z',
    sortMinutes: 'Pemakaian terbanyak',
    sortStatus: 'Status',
    sortVertical: 'Jenis bisnis',
    orderAsc: 'Naik',
    orderDesc: 'Turun',
    showTest: 'Tampilkan {n} indikasi uji',
    testBadge: 'Indikasi uji',
    testHiddenSuffix: '{n} indikasi uji disembunyikan',
    clearFilters: 'Hapus filter',
    exportAll: 'Ekspor hasil filter',
    exportSelected: 'Ekspor {n} terpilih',
    exportFailed: 'Gagal mengunduh CSV.',
    selectedCount: '{n} bisnis dipilih',
    clearSelection: 'Kosongkan pilihan',
    countLine: 'Menampilkan {shown} dari {total} bisnis yang cocok',
    selectPage: 'Pilih semua pada halaman ini',
    loading: 'Memuat bisnis…',
    loadFailed: 'Gagal memuat bisnis — periksa koneksi lalu muat ulang.',
    emptyTitle: 'Belum ada bisnis',
    emptyHint: 'Belum ada tenant tercatat di platform ini.',
    filterEmptyTitle: 'Tidak ada hasil untuk filter ini',
    filterEmptyHint: 'Ubah kata kunci atau filter — ini bukan berarti database kosong.',
    pageInfo: 'Halaman {page} dari {total}',
    prevPage: 'Sebelumnya',
    nextPage: 'Berikutnya',
    colBusiness: 'Bisnis',
    colVertical: 'Jenis',
    colStatus: 'Status',
    colPlan: 'Paket',
    colMinutes: 'Pemakaian (mnt)',
    colJoined: 'Bergabung',
    detailBack: 'Kembali ke daftar bisnis',
    detailLoading: 'Memuat detail bisnis…',
    detailLoadFailed: 'Gagal memuat detail bisnis.',
    detailNotFound: 'Bisnis tidak ditemukan',
    secSubscriptions: 'Riwayat paket layanan',
    secInvoices: 'Tagihan',
    secUsage: 'Pemakaian',
    secContainers: 'Container',
    secDiagnostics: 'Diagnostik',
    invoiceReadonlyHint: 'Tagihan hanya untuk ditinjau — tidak ada tindakan pembayaran di sini.',
    unknownLabel: 'Belum tersedia',
    quotaUnknown: 'Kuota periode belum tersedia dari sumber resmi.',
    contactUnknown: 'Kontak bisnis belum tersedia dari sumber resmi.',
    readinessUnknown: 'Status kesiapan layanan belum tersedia — jangan disimpulkan dari status tenant.',
    totalMinutes: 'Total menit',
    minutes30d: '30 hari',
    copyId: 'Salin ID',
    copied: 'Tersalin',
    emptySubs: 'Belum ada riwayat paket.',
    emptyInvoices: 'Belum ada tagihan tercatat.',
    emptyContainers: 'Belum ada container tercatat.',
    colPeriod: 'Periode layanan',
    colAmount: 'Nilai',
    colKind: 'Jenis',
    colPaid: 'Dibayar',
    colContainer: 'Container',
    colState: 'State',
    colPort: 'Port',
    colHeartbeat: 'Heartbeat terakhir',
    aiInbox: {
      title: 'AI Inbox',
      effect: 'Saat dihentikan, Voice Now berhenti membaca dan membalas chat WhatsApp bisnis ini, termasuk balasan tim dari Inbox dan pesan tindak lanjut permintaan. Panggilan suara tidak terpengaruh.',
      owner: 'Perubahan berlaku dalam sekitar satu menit. Pemilik bisnis tidak melihat sakelar ini dan tidak dapat membatalkannya.',
      loading: 'Memuat status AI Inbox…',
      loadFailed: 'Status AI Inbox belum dapat dimuat. Coba lagi sebelum mengubahnya.',
      stopped: 'Dihentikan operator',
      notStopped: 'Tidak dihentikan',
      reasonShown: 'Alasan: {reason}',
      noReason: 'Tanpa alasan tercatat',
      switchLabel: 'Hentikan AI Inbox untuk bisnis ini',
      saving: 'Menyimpan perubahan…',
      saveFailed: 'Perubahan belum dapat dipastikan. Status dimuat ulang dari server — periksa, lalu coba lagi bila perlu.',
      confirmTitle: 'Hentikan AI Inbox untuk {name}?',
      confirmDesc: 'Dalam sekitar satu menit Voice Now berhenti membaca dan membalas chat WhatsApp bisnis ini, termasuk balasan tim. Panggilan suara tidak terpengaruh. Pemilik tidak dapat membatalkannya; hanya operator yang dapat mencabutnya di halaman ini.',
      reasonLabel: 'Alasan (opsional)',
      reasonHelp: 'Maksimal 300 karakter. Hanya terlihat oleh operator.',
      confirmSubmit: 'Hentikan AI Inbox',
      stoppedToast: 'AI Inbox dihentikan untuk bisnis ini. Berlaku dalam sekitar satu menit.',
      resumedToast: 'Penghentian dicabut. Dalam sekitar satu menit AI Inbox kembali mengikuti paket, persetujuan, dan pengaturan pemilik.',
    },
  },
};

export default adminId;
