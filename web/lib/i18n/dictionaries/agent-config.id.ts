/** Kamus agentConfig — ID adalah sumber copy; tipe di file ini yang dijaga parity-nya oleh agent-config.en.ts. */
export type AgentConfigDict = {
  tabs: Record<'template' | 'workflow' | 'voice' | 'prompt' | 'rules' | 'integrations' | 'greet' | 'handle' | 'advanced', string>;
  tabsAria: string;
  greet: { title: string; sub: string; livePreview: string; noPersona: string };
  handle: {
    title: string;
    sub: string;
    movedBody: string;
    openFlow: string;
    openTest: string;
    /** D-24 — Human Inbox fallback saat AI berhenti karena kredit habis. */
    inboxTitle: string;
    inboxBody: string;
    inboxPreviewTitle: string;
    inboxPreviewBody: string;
    inboxOpen: string;
  };
  header: {
    /** {name} = nama bisnis */
    title: string;
    businessFallback: string;
    dirty: string;
    sub: string;
    publish: string;
    publishing: string;
    discard: string;
    discardConfirm: string;
  };
  empty: { noTenant: string; loadError: string };
  template: {
    title: string;
    sub: string;
    pickAria: string;
    inUse: string;
    /** kalimat dibelah karena nama template dibungkus <strong> */
    selectedBefore: string;
    selectedAfter: string;
    none: string;
    desc: Record<'restoran' | 'villa' | 'klinik' | 'retail' | 'kustom', string>;
    businessTypeNote: string;
    businessTypeLabel: string;
    businessTypeEmpty: string;
    changeBusinessType: string;
    applyTitle: string;
    applyBody: string;
    applyCta: string;
    applyConfirmTitle: string;
    applyConfirmBody: string;
    applyConfirmOk: string;
    applyConfirmCancel: string;
    applyDone: string;
  };
  workflow: {
    title: string;
    sub: string;
    on: string;
    off: string;
    intentsLabel: string;
    intents: Record<'faq' | 'reservation' | 'escalation', string>;
    timeout: string;
    timeoutHelp: string;
    fallbackLabel: string;
    fallbackOfferStaff: string;
    fallbackRetry: string;
    closing: string;
    closingPlaceholder: string;
    flowPreview: string;
    branch: Record<'faq' | 'reservation' | 'escalation', { name: string; sub: string }>;
  };
  voice: {
    title: string;
    sub: string;
    activeLanguage: string;
    /** Pilihan bahasa default agen — menentukan bahasa greeting; auto = ikuti penelepon. */
    languageOptions: Record<'id' | 'en' | 'auto', string>;
    languageHelp: string;
    registerLabel: string;
    registers: Record<'kak' | 'netral' | 'profesional' | 'bapak_ibu', string>;
    registerHelp: string;
    /** VP-06 — pemilih persona suara (kartu) di tab Suara & Bahasa; DP-04: persona jadi satu-satunya kontrol suara. */
    personaTitle: string;
    personaSub: string;
    personaListen: string;
    personaListening: string;
    personaSelected: string;
    personaNone: string;
    personaLoadFailed: string;
    showAll: string;
    showRec: string;
    /** D-24 — suara kurasi ElevenLabs (GET /api/agents/voices). */
    voiceTitle: string;
    voiceSub: string;
    voiceListen: string;
    voiceSelected: string;
    voiceUnavailable: string;
    voiceEmpty: string;
    voiceRetry: string;
    /** Persona = gaya bicara/identitas; suara kini datang dari katalog ElevenLabs. */
    personaNote: string;
  };
  /** D-24 — hak paket yang bergerbang di konfigurasi agen. */
  features: {
    title: string;
    sub: string;
    kb: string;
    concurrent: string;
    booking: string;
    analytics: string;
    dataCollection: string;
    cloning: string;
    webhook: string;
    included: string;
    gated: string;
    upgrade: string;
    planLabel: string;
    /** D-24 — field data collection (Pro ke atas). */
    collectTitle: string;
    collectSub: string;
    collectName: string;
    collectPhone: string;
    collectPax: string;
    collectGate: string;
  };
  prompt: {
    title: string;
    sub: string;
    persona: string;
    personaPlaceholder: string;
    greeting: string;
    greetingPlaceholder: string;
  };
  rules: {
    title: string;
    sub: string;
    collect: Record<'name' | 'pax', string>;
    unsure: string;
    unsureEscalate: string;
    unsureReask: string;
    afterHours: string;
    afterHoursAnswerNote: string;
    afterHoursInfoOnly: string;
  };
  /** §6.3 — kolom kanan: pratinjau, status, ringkasan, sebelum menerbitkan. */
  rail: {
    aria: string;
    preview: { title: string; note: string };
    status: { title: string; pending: string; draft: string; same: string };
    summary: {
      title: string;
      voice: string;
      template: string;
      needs: string;
      hours: string;
      services: string;
      docs: string;
      escalation: string;
      none: string;
      notSet: string;
      /** {n} = jumlah */
      needsCount: string;
      servicesCount: string;
      docsCount: string;
      editKnowledge: string;
    };
    before: { title: string; lines: string[]; cta: string };
  };
  footer: {
    seeInstructions: string;
    instructionsTitle: string;
    instructionsEmpty: string;
  };
  toast: {
    rejected422: string;
    published: string;
    publishFailed: string;
    /** {status} = kode HTTP */
    previewFailed: string;
    previewError: string;
  };
};

export const agentConfigId: AgentConfigDict = {
  tabs: {
    template: 'Template',
    workflow: 'Alur',
    voice: 'Suara & Bahasa',
    prompt: 'Gaya bicara & persona',
    rules: 'Aturan & Eskalasi',
    integrations: 'Integrasi',
    greet: 'Sapaan & suara',
    handle: 'Cara menangani',
    advanced: 'Lanjutan',
  },
  tabsAria: 'Bagian konfigurasi agen',
  greet: {
    title: 'Sapaan & suara',
    sub: 'Atur sapaan pembuka dan suara agen Anda.',
    livePreview: 'Contoh langsung',
    noPersona: 'Belum ada persona terpilih',
  },
  features: {
    title: 'Hak paket',
    sub: 'Fitur yang aktif mengikuti paket Anda. Fitur bertanda terkunci tersedia pada paket yang lebih tinggi.',
    kb: 'Knowledge base',
    concurrent: 'Panggilan serentak',
    booking: 'VoiceNow Booking',
    analytics: 'Analisis',
    dataCollection: 'Pengumpulan data',
    cloning: 'Instant Voice Cloning',
    webhook: 'Webhook/API/CRM',
    included: 'Aktif',
    gated: 'Terkunci',
    upgrade: 'Lihat paket',
    planLabel: 'Paket',
    collectTitle: 'Pengumpulan data',
    collectSub: 'Field yang dicatat agen dari percakapan. Tersedia pada Pro ke atas.',
    collectName: 'Nama penelepon',
    collectPhone: 'Nomor telepon',
    collectPax: 'Jumlah tamu / tanggal',
    collectGate: 'Pengumpulan data tersedia mulai paket Pro. Pada Starter, agen hanya mencatat ringkasan permintaan.',
  },
  handle: {
    title: 'Cara menangani',
    sub: 'Alur kerja agen ada di satu tempat: halaman Alur agen.',
    movedBody: 'Agen mengikuti alur di halaman Alur agen: apa yang ditanyakan, kapan dioper ke tim, dan data apa yang dicatat. Sunting di sana supaya perubahan benar-benar dipakai saat panggilan.',
    openFlow: 'Buka alur agen',
    openTest: 'Uji agen',
    inboxTitle: 'AI berhenti, pesan tetap masuk ke Inbox',
    inboxBody: 'Saat kredit habis, AI berhenti menjawab dan telepon masuk tidak diangkat AI. Pesan chat tetap masuk ke Inbox untuk dibalas staf tanpa biaya AI.',
    inboxPreviewTitle: 'Contoh pesan yang tetap masuk',
    inboxPreviewBody: '“Halo, masih buka besok?”, pesan ini tetap tampil di Inbox meski AI berhenti, dan staf bisa membalas manual.',
    inboxOpen: 'Buka Inbox',
  },
  header: {
    title: 'Konfigurasi Agen, {name}',
    businessFallback: 'Bisnis Anda',
    dirty: 'Ada perubahan belum diterbitkan',
    sub: 'Atur template, suara, dan gaya bicara agen agar sesuai dengan bisnis Anda.',
    publish: 'Terbitkan perubahan',
    publishing: 'Menerbitkan…',
    discard: 'Buang perubahan',
    discardConfirm: 'Buang perubahan yang belum disimpan?',
  },
  empty: {
    noTenant: 'Belum ada bisnis untuk akun ini, buat dulu lewat onboarding agar agen bisa dikonfigurasi.',
    loadError: 'Konfigurasi agen belum tersedia, periksa koneksi API lalu muat ulang halaman.',
  },
  template: {
    title: 'Template Agen',
    sub: 'Fondasi alur agen, terpisah dari jenis bisnis Anda.',
    pickAria: 'Pilih template agen',
    inUse: 'Dipakai',
    selectedBefore: 'Template yang dipilih: ',
    selectedAfter: '. Mengubah template tidak menghapus data yang sudah Anda isi, tekan Terbitkan perubahan untuk menyimpan & mengaktifkan.',
    none: 'Belum dipilih',
    desc: {
      restoran: 'Reservasi, menu, jam operasional',
      villa: 'Informasi, reservasi, fasilitas, check-in',
      klinik: 'Janji temu, layanan, harga, konsultasi',
      retail: 'Produk, stok, lokasi, promo',
      kustom: 'Mulai dari nol sesuai kebutuhan',
    },
    businessTypeNote: 'Jenis bisnis menentukan kosakata dan contoh data. Ia diatur saat pendaftaran dan bisa diubah di Pengaturan, bukan di halaman ini.',
    businessTypeLabel: 'Jenis bisnis',
    businessTypeEmpty: 'Belum diisi',
    changeBusinessType: 'Ubah di Pengaturan',
    applyTitle: 'Template agen',
    applyBody: 'Memasang template akan MENGGANTI alur yang sekarang: kebutuhan, pertanyaan, dan aturan pengalihan. Data bisnis dan Pengetahuan tidak tersentuh. Anda akan diminta konfirmasi.',
    applyCta: 'Terapkan template',
    applyConfirmTitle: 'Ganti alur dengan template ini?',
    applyConfirmBody: 'Alur yang sekarang akan diganti. Tindakan ini tidak bisa dibatalkan; simpan dulu bila ada perubahan yang ingin dipertahankan.',
    applyConfirmOk: 'Ya, terapkan',
    applyConfirmCancel: 'Batal',
    applyDone: 'Template diterapkan',
  },
  workflow: {
    title: 'Alur percakapan',
    sub: 'Susun alur panggilan agar agen merespons dengan tepat.',
    on: 'Aktif',
    off: 'Nonaktif',
    intentsLabel: 'Cabang intent aktif',
    intents: {
      faq: 'Pertanyaan umum',
      reservation: 'Reservasi, catat permintaan booking',
      escalation: 'Eskalasi, teruskan ke staf',
    },
    timeout: 'Timeout respons (detik)',
    timeoutHelp: '3-30 detik.',
    fallbackLabel: 'Fallback bila tidak yakin',
    fallbackOfferStaff: 'Tawarkan staf',
    fallbackRetry: 'Coba ulangi pertanyaan',
    closing: 'Kalimat penutup',
    closingPlaceholder: 'Terima kasih telah menghubungi…',
    flowPreview: 'Pratinjau alur',
    branch: {
      faq: { name: 'Pertanyaan umum', sub: 'Jam buka, harga, lokasi' },
      reservation: { name: 'Reservasi', sub: 'Catat permintaan' },
      escalation: { name: 'Teruskan ke Staf', sub: 'Jika perlu' },
    },
  },
  voice: {
    title: 'Suara & Bahasa',
    sub: 'Sesuaikan bagaimana agen terdengar di telepon.',
    activeLanguage: 'Bahasa agen',
    languageOptions: { id: 'Indonesia', en: 'English', auto: 'Otomatis' },
    languageHelp: 'Agen menyapa dalam bahasa ini. Otomatis = mengikuti bahasa penelepon.',
    registerLabel: 'Sapaan pelanggan',
    registers: { kak: 'Kak', netral: 'Netral', profesional: 'Profesional', bapak_ibu: 'Pak / Bu' },
    registerHelp: 'Cara agen menyapa sepanjang panggilan.',
    personaTitle: 'Persona suara',
    personaSub: 'Satu suara konsisten, otomatis fasih di Indonesia dan Inggris. Dengarkan lalu pilih satu.',
    personaListen: 'Dengarkan',
    personaListening: 'Memuat…',
    personaSelected: 'Dipilih',
    personaNone: 'Belum ada persona aktif, suara agen masih memakai konfigurasi saat ini.',
    personaLoadFailed: 'Daftar persona gagal dimuat, coba muat ulang halaman.',
    showAll: 'Lihat semua {n} persona',
    showRec: 'Hanya rekomendasi',
    voiceTitle: 'Suara agen',
    voiceSub: 'Pilih satu suara dari katalog. Suara ini yang dipakai agen saat berbicara di telepon.',
    voiceListen: 'Dengarkan',
    voiceSelected: 'Suara terpilih',
    voiceUnavailable: 'Katalog suara belum dapat dimuat. Coba lagi sebentar; pilihan suara yang tersimpan tidak berubah.',
    voiceEmpty: 'Belum ada suara kurasi yang tersedia untuk akun ini.',
    voiceRetry: 'Muat ulang katalog',
    personaNote: 'Persona mengatur gaya bicara dan identitas agen; suara diambil dari katalog di atas.',
  },
  prompt: {
    title: 'Gaya bicara & persona',
    sub: 'Atur identitas, salam, dan instruksi inti untuk agen AI.',
    persona: 'Persona agen',
    personaPlaceholder: 'Ramah, profesional, dan membantu…',
    greeting: 'Salam pembuka',
    greetingPlaceholder: 'Halo! Terima kasih telah menghubungi…',
  },
  rules: {
    title: 'Aturan Reservasi & Eskalasi',
    sub: 'Atur data yang dicatat dan kapan permintaan diteruskan ke staf.',
    collect: {
      name: 'Catat nama bila disebut',
      pax: 'Catat jumlah orang bila disebut',
    },
    unsure: 'Jika tidak yakin menjawab',
    unsureEscalate: 'Teruskan ke staf',
    unsureReask: 'Minta ulang pertanyaan',
    afterHours: 'Jika di luar jam kerja',
    afterHoursAnswerNote: 'Tetap jawab + catat permintaan',
    afterHoursInfoOnly: 'Info jam operasional saja',
  },
  rail: {
    aria: 'Panel pendukung',
    preview: { title: 'Pratinjau', note: 'Pratinjau mengikuti draf, bukan versi yang sedang aktif.' },
    status: {
      title: 'Status',
      pending: 'Ada perubahan yang belum disimpan.',
      draft: 'Perubahan tersimpan sebagai draf dan belum terbit.',
      same: 'Draf sama dengan versi yang terbit.',
    },
    summary: {
      title: 'Ringkasan konfigurasi',
      voice: 'Suara',
      template: 'Template',
      needs: 'Kebutuhan',
      hours: 'Jam',
      services: 'Layanan',
      docs: 'Dokumen',
      escalation: 'Eskalasi',
      none: 'Belum ada',
      notSet: 'Belum diisi',
      needsCount: '{n} aktif',
      servicesCount: '{n} terpilih',
      docsCount: '{n} berkas',
      editKnowledge: 'Ubah jam dan layanan',
    },
    before: {
      title: 'Sebelum menerbitkan',
      lines: [
        'Perubahan draf belum didengar pelanggan mana pun.',
        'Uji dulu di Uji agen; percakapan di sana memakai draf ini.',
        'Terbitkan bila jawabannya sudah sesuai.',
      ],
      cta: 'Uji jawaban dulu',
    },
  },

  toast: {
    rejected422: 'Draf belum bisa disimpan, periksa isian yang ditandai lalu coba lagi.',
    published: 'Perubahan berhasil diterbitkan. Agen Anda kini memakai konfigurasi terbaru.',
    publishFailed: 'Gagal menerbitkan perubahan.',
    previewFailed: 'Contoh suara gagal dimuat (HTTP {status}).',
    previewError: 'Gagal memutar contoh suara.',
  },
  footer: {
    seeInstructions: 'Lihat instruksi',
    instructionsTitle: 'Instruksi yang dibaca agen',
    instructionsEmpty: 'Belum ada instruksi yang bisa ditampilkan.',
  },
};
