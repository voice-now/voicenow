/** Kamus dashboard — ID adalah sumber copy; tipe di file ini yang dijaga parity-nya oleh dashboard.en.ts. */
export type DashboardDict = {
  /** Papan tiket (F3) — tiga kolom: perlu keputusan, dikonfirmasi, beres. */
  board: {
    untitled: string;
    escalated: string;
    pax: string;
    nights: string;
    justNow: string;
    ageHours: string;
    ageDays: string;
    needsDecision: string;
    confirmed: string;
    done: string;
    clearColumn: string;
    /** Kartu contoh saat papan masih kosong (empty state 17 Nov). */
    sample: { label: string; name: string; meta: string; body: string; confirm: string };
    /** OPS-04 — papan terbit tanpa tiket: empty state dengan aksi nyata, bukan contoh. */
    emptyTitle: string;
    emptyBody: string;
    /** Fase draf: arahkan ke editor agen, bukan kartu contoh. */
    emptyBodyDraft: string;
    /** Varian saat WhatsApp belum terhubung: arahkan ke connect, bukan reservasi. */
    emptyBodyWa: string;
    emptyTestCta: string;
    emptyReservationsCta: string;
    emptyConnectCta: string;
    emptyColumn: string;
    viewAll: string;
    errorBody: string;
    escalationReason: string;
    summary: string;
    detail: string;
    delivery: string;
    deliveryLoading: string;
    deliveryUnknown: string;
    deliveryNone: string;
    intentStatus: Record<'pending' | 'sent' | 'failed' | 'unknown', string>;
    cancel: string;
    complete: string;
    confirm: string;
  };
  /** Daftar langkah untuk tenant draft — pengganti gerbang onboarding. */
  checklist: {
    title: string;
    /** Judul kartu rel kanan fase draf (§6.2: satu kartu, bukan dua). */
    activateTitle: string;
    remaining: string;
    open: string;
    basics: string;
    voice: string;
    knowledge: string;
    flow: string;
    test: string;
    publish: string;
    connect: string;
    /** §6.2: "{done} dari {total}" + kalimat penenang + Mulai/perkiraan di langkah berjalan. */
    progress: string;
    note: string;
    start: string;
    doneLabel: string;
    eta: Record<'tugas' | 'knowledge' | 'flow' | 'test' | 'publish', string>;
  };
  /** K13/F7: kartu rel kanan saat ada otomasi yang belum ditinjau. */
  /** Halaman Mulai: Dashboard selama tenant belum aktif (empty state 17 Nov). */
  setup: {
    greeting: string;
    subtitle: string;
    progress: string;
    sentences: Record<'tugas' | 'knowledge' | 'flow' | 'test' | 'publish' | 'connect', string>;
    ctas: Record<'tugas' | 'knowledge' | 'flow' | 'test' | 'publish' | 'connect', string>;
    help: { title: string; chat: string; docs: string; guide: string };
  };
  finishSetup: {
    title: string;
    setupBody: string;
    connectBody: string;
    setupCta: string;
    connectCta: string;
  };
  automationReview: {
    title: string;
    body: string;
    cta: string;
  };
  /** K8/F7: ringkasan 7 hari satu baris saat papan memimpin. */
  summary7d: {
    label: string;
    calls: string;
    requests: string;
    resolved: string;
    view: string;
  };
  /** Teks yang tertanam di components/vn/* (dipakai dashboard & agent config) */
  vn: {
    stepAria: string;
    stepAriaDone: string;
    stepAriaCurrent: string;
    flowGreeting: string;
    flowClassify: string;
    flowClosing: string;
  };
  /** Dashboard Compact V3 (UI-P07) — status → metrik → antrean → aktivitas + rail uji agen. */
  v3: {
    title: string;
    businessFallback: string;
    modelTitle: string;
    modelSub: string;
    modelManage: string;
    modelSetUp: string;
    modelLoading: string;
    modelError: string;
    modelNotConfigured: string;
    reviewQueue: string;
    testAgent: string;
    /** §6.2 — pil status dengan nama persona ({name}) dan aksi utama per fase. */
    pillDraft: string;
    pillWaiting: string;
    pillLinked: string;
    pillChatLinked: string;
    publishAgent: string;
    connectWa: string;
    testCall: string;
    activityEmptyDraft: string;
    /** OPS-04 — aktivitas kosong tetap memberi aksi uji agen. */
    activityEmptyTitle: string;
    activityEmptyBody: string;
    statusDraft: string;
    statusReady: string;
    statusSuspended: string;
    statusQr: string;
    statusOffline: string;
    statusChecking: string;
    statusPaused: string;
    statusExpired: string;
    /** Pemakaian & batas keras dari operator (tanpa saldo atau langganan). */
    usageTitle: string;
    usageSub: string;
    usageCalls: string;
    usageAnswered: string;
    usageAvg: string;
    usageLimitNote: string;
    pause: string;
    resume: string;
    pauseTitle: string;
    pauseDesc: string;
    /** Konsekuensi jeda yang benar-benar ada di backend, satu butir per kalimat. */
    pauseEffects: string[];
    pauseDone: string;
    resumeDone: string;
    personaUnlinked: string;
    mAnswered: string;
    mInbound: string;
    mNeedConfirm: string;
    last7Days: string;
    byTeam: string;
    queueTitle: string;
    openQueue: string;
    queueEmpty: string;
    untitled: string;
    review: string;
    moreWaiting: string;
    activityTitle: string;
    allCalls: string;
    activityEmpty: string;
    unknownCaller: string;
    turns: string;
    noConversation: string;
    testBody: string;
    tryAnswers: string;
    knowledgeCta: string;
  };
  /** OPS-24 — ringkasan operasional: pemilih periode, strip KPI, antrean
   *  keputusan, status agen, grafik volume, rasio penyelesaian, kanal aktif. */
  ops: {
    periodLabel: string;
    periodToday: string;
    period7d: string;
    period30d: string;
    contextLine: string;
    kpiCalls: string;
    kpiAnswered: string;
    kpiRequests: string;
    kpiAvg: string;
    kpiSeconds: string;
    kpiEmpty: string;
    decisionTitle: string;
    decisionSub: string;
    decisionEmpty: string;
    decisionEmptyBody: string;
    review: string;
    agentTitle: string;
    readinessTitle: string;
    readinessDone: string;
    volumeTitle: string;
    seriesCalls: string;
    seriesAnswered: string;
    readout: string;
    chartEmpty: string;
    completionTitle: string;
    completionCaption: string;
    completionEmpty: string;
    channelsTitle: string;
    channelsEmpty: string;
    channelVoice: string;
    channelWhatsApp: string;
    channelCalls: string;
    openInbox: string;
    loadingLabel: string;
    errorTitle: string;
    errorBody: string;
    retry: string;
    onboardingTitle: string;
    onboardingBody: string;
    onboardingCta: string;
    onboardingStep: string;
    emptyTitle: string;
    emptyBody: string;
    emptyCta: string;
  };
};

export const dashboardId: DashboardDict = {
  board: {
    untitled: 'Tanpa nama',
    escalated: 'Minta dihubungi',
    pax: 'tamu',
    nights: 'malam',
    justNow: 'baru masuk',
    ageHours: '{n} jam lalu',
    ageDays: '{n} hari lalu',
    needsDecision: 'Perlu keputusan',
    confirmed: 'Dikonfirmasi',
    done: 'Beres',
    clearColumn: 'Tidak ada yang menunggu keputusan.',
    sample: {
      label: 'Contoh, bukan data pelanggan',
      name: 'Rina',
      meta: 'Panggilan, Kamis 19.00',
      body: 'Meja untuk 4 orang, minta area luar ruangan.',
      confirm: 'Konfirmasi',
    },
    emptyTitle: 'Belum ada permintaan',
    emptyBody: 'Permintaan masuk muncul di sini setelah agen menerima panggilan. Coba agen dulu untuk memastikan jawabannya, atau buka reservasi.',
    emptyBodyDraft: 'Terbitkan agen lebih dulu agar permintaan dari pelanggan bisa masuk ke meja depan.',
    emptyBodyWa: 'Hubungkan WhatsApp agar agen bisa menerima panggilan dan mencatat permintaan di sini.',
    emptyTestCta: 'Uji agen',
    emptyReservationsCta: 'Buka reservasi',
    emptyConnectCta: 'Hubungkan WhatsApp',
    emptyColumn: 'Belum ada.',
    viewAll: 'Lihat semua permintaan',
    errorBody: 'Papan belum bisa dimuat. Coba muat ulang halaman ini.',
    escalationReason: 'Alasan diserahkan ke tim',
    summary: 'Ringkasan agen',
    detail: 'Rincian permintaan',
    delivery: 'Pengiriman WhatsApp',
    deliveryLoading: 'Memeriksa pengiriman…',
    deliveryUnknown: 'Status pengiriman tidak dapat diperiksa sekarang.',
    deliveryNone: 'Belum ada pesan yang disiapkan untuk tiket ini.',
    intentStatus: { pending: 'Menunggu', sent: 'Dikirim', failed: 'Gagal', unknown: 'Tidak pasti' },
    cancel: 'Batalkan',
    complete: 'Selesai',
    confirm: 'Konfirmasi',
  },
  checklist: {
    title: 'Selesaikan agar agen menerima panggilan',
    activateTitle: 'Aktifkan agen',
    remaining: '{n} langkah lagi',
    open: 'Buka',
    basics: 'Pilih tugas dan suara',
    voice: 'Suara agen',
    knowledge: 'Lengkapi pengetahuan',
    flow: 'Tinjau alur agen',
    test: 'Uji panggilan',
    publish: 'Terbitkan dan hubungkan WhatsApp',
    connect: 'Hubungkan WhatsApp',
    progress: '{done} dari {total}',
    note: 'Dashboard tetap bisa dipakai sebelum semua langkah selesai.',
    start: 'Mulai',
    doneLabel: 'selesai',
    eta: {
      tugas: 'sekitar 2 menit',
      knowledge: 'sekitar 5 menit',
      flow: 'sekitar 3 menit',
      test: 'sekitar 1 menit',
      publish: 'sekitar 3 menit',
    },
  },
  setup: {
    greeting: 'Halo, {business}.',
    subtitle: '{persona} hampir siap menerima panggilan.',
    progress: '{done} dari {total} selesai',
    sentences: {
      tugas: 'Tugas: {template}. Suara: {persona}.',
      knowledge: 'Jam buka, layanan, dan dokumen yang dipakai {persona} untuk menjawab.',
      flow: 'Apa yang ditanyakan {persona} dan kapan diteruskan ke staf.',
      test: 'Dengar {persona} menjawab dari browser sebelum pelanggan mendengarnya.',
      publish: 'Terbitkan agen, lalu hubungkan nomor WhatsApp lewat pendaftaran resmi Meta.',
      connect: 'Hubungkan nomor WhatsApp sebelum {date}.',
    },
    ctas: {
      tugas: 'Ubah',
      knowledge: 'Isi pengetahuan',
      flow: 'Tinjau alur',
      test: 'Uji panggilan',
      publish: 'Terbitkan agen',
      connect: 'Hubungkan WhatsApp',
    },
    help: {
      title: 'Butuh bantuan?',
      chat: 'Chat dengan tim',
      docs: 'Dokumentasi',
      guide: 'Panduan',
    },
  },
  finishSetup: {
    title: 'Selesaikan penyiapan',
    setupBody: 'Hubungkan WhatsApp dan selesaikan penyiapan agen agar agen bisa menerima pesan.',
    connectBody: 'Hubungkan WhatsApp agar agen bisa menerima pesan.',
    setupCta: 'Selesaikan penyiapan',
    connectCta: 'Hubungkan WhatsApp',
  },
  automationReview: {
    title: 'Otomasi menunggu ditinjau',
    body: 'Ada otomasi yang belum aktif. Periksa sekali, lalu aktifkan bila sudah cocok.',
    cta: 'Tinjau otomasi',
  },
  summary7d: {
    label: '7 hari terakhir',
    calls: 'panggilan dijawab',
    requests: 'permintaan masuk',
    resolved: 'selesai',
    view: 'Lihat panggilan',
  },
  vn: {
    stepAria: 'Langkah {n}: {label}',
    stepAriaDone: 'Langkah {n}: {label} (selesai)',
    stepAriaCurrent: 'Langkah {n}: {label} (sedang)',
    flowGreeting: 'Salam Pembuka',
    flowClassify: 'Klasifikasi Permintaan',
    flowClosing: 'Penutup',
  },
  v3: {
    title: 'Dashboard',
    businessFallback: 'Bisnis Anda',
    modelTitle: 'Model AI',
    modelSub: 'Model yang dipakai instalasi ini untuk balasan AI',
    modelManage: 'Kelola',
    modelSetUp: 'Atur model',
    modelLoading: 'Memeriksa model…',
    modelError: 'Status model belum tersedia.',
    modelNotConfigured: 'Belum ada model. Balasan AI nonaktif sampai model disimpan.',
    reviewQueue: 'Tinjau {n} permintaan',
    testAgent: 'Uji agen',
    pillDraft: '{name} belum terbit',
    pillWaiting: '{name} menunggu WhatsApp terhubung',
    pillLinked: 'WhatsApp tertaut',
    pillChatLinked: 'WhatsApp tertaut · Coexistence (chat)',
    publishAgent: 'Terbitkan agen',
    connectWa: 'Hubungkan WhatsApp',
    testCall: 'Uji panggilan',
    activityEmptyDraft: 'Panggilan muncul setelah agen menerima panggilan pertama. Anda bisa mencobanya lebih dulu lewat uji panggilan.',
    activityEmptyTitle: 'Belum ada panggilan',
    activityEmptyBody: 'Panggilan akan muncul di sini setelah agen menerima panggilan pertama. Coba agen dulu untuk memastikan jawabannya.',
    statusDraft: 'Belum diterbitkan',
    statusReady: 'Siap menerima panggilan',
    statusSuspended: 'Layanan ditangguhkan',
    statusQr: 'Menunggu koneksi WhatsApp',
    statusOffline: 'WhatsApp terputus',
    statusChecking: 'Memeriksa layanan…',
    statusPaused: 'Agen dijeda, panggilan dan chat tidak dijawab',
    statusExpired: 'Agen tidak aktif. Operator dapat menyalakannya lagi.',
    usageTitle: 'Pemakaian periode ini',
    usageSub: 'Aktivitas terukur, bukan saldo',
    usageCalls: 'Panggilan ditangani',
    usageAnswered: 'Panggilan terjawab',
    usageAvg: 'Rata-rata durasi panggilan',
    usageLimitNote:
      'Operator menetapkan batas keras lewat AI_USAGE_UNIT_LIMIT (unit pemakaian per siklus) dan AI_CONCURRENCY_CAP (panggilan serentak). Saat batas tercapai, AI berhenti dan pesan masuk tetap di Inbox untuk tim Anda.',
    pause: 'Jeda agen',
    resume: 'Lanjutkan agen',
    pauseTitle: 'Jeda agen?',
    pauseDesc: 'Anda bisa melanjutkan agen kapan saja dari Dashboard.',
    pauseEffects: [
      'Agen berhenti menjawab panggilan dan chat.',
      'Panggilan masuk berdering di ponsel bisnis Anda.',
      'Tim Anda tetap bisa membalas chat dari Inbox.',
    ],
    pauseDone: 'Agen dijeda. Berlaku dalam 1 menit.',
    resumeDone: 'Agen dilanjutkan. Berlaku dalam 1 menit.',
    personaUnlinked: 'Suara belum tertaut, pilih di Agen Saya',
    mAnswered: 'Panggilan terjawab',
    mInbound: 'Permintaan masuk',
    mNeedConfirm: 'Perlu konfirmasi',
    last7Days: '7 hari terakhir',
    byTeam: 'Keputusan tim Anda',
    queueTitle: 'Papan permintaan',
    openQueue: 'Buka antrean',
    queueEmpty: 'Tidak ada permintaan menunggu. Agen mencatat permintaan baru di sini.',
    untitled: 'Tanpa nama',
    review: 'Tinjau',
    moreWaiting: '{n} permintaan lainnya menunggu',
    activityTitle: 'Panggilan terbaru',
    allCalls: 'Semua panggilan',
    activityEmpty: 'Belum ada panggilan. Uji agen atau hubungkan WhatsApp untuk memulai.',
    unknownCaller: 'Penelepon tak dikenal',
    turns: '{n} giliran bicara',
    noConversation: 'Tanpa percakapan',
    testBody: 'Dengarkan cara agen menjawab pelanggan lewat panggilan uji dari browser.',
    tryAnswers: 'Coba jawaban agen',
    knowledgeCta: 'Lengkapi pengetahuan',
  },
  ops: {
    periodLabel: 'Periode',
    periodToday: 'Hari ini',
    period7d: '7 hari',
    period30d: '30 hari',
    contextLine: 'Ringkasan pekerjaan agen dan antrean tim',
    kpiCalls: 'Panggilan',
    kpiAnswered: 'Terjawab',
    kpiRequests: 'Permintaan tercatat',
    kpiAvg: 'Rata-rata durasi',
    kpiSeconds: '{n} dtk',
    kpiEmpty: 'Belum ada angka',
    decisionTitle: 'Perlu keputusan Anda',
    decisionSub: '{n} permintaan menunggu konfirmasi tim',
    decisionEmpty: 'Tidak ada antrean yang tertunda',
    decisionEmptyBody: 'Semua permintaan sudah ditangani. Antrean baru muncul di sini begitu agen mencatat permintaan tamu.',
    review: 'Tinjau',
    agentTitle: 'Status agen aktif',
    readinessTitle: 'Kesiapan',
    readinessDone: '{done} dari {total} siap',
    volumeTitle: 'Volume percakapan',
    seriesCalls: 'Panggilan',
    seriesAnswered: 'Terjawab',
    readout: '{date}: {calls} panggilan, {answered} terjawab',
    chartEmpty: 'Belum ada data pada periode ini.',
    completionTitle: 'Rasio penyelesaian',
    completionCaption: 'Terjawab',
    completionEmpty: 'Belum ada panggilan',
    channelsTitle: 'Distribusi kanal aktif',
    channelsEmpty: 'Belum ada kanal terhubung.',
    channelVoice: 'Panggilan suara',
    channelWhatsApp: 'WhatsApp',
    channelCalls: '{n} panggilan',
    openInbox: 'Buka Inbox',
    loadingLabel: 'Memuat ringkasan operasional',
    errorTitle: 'Ringkasan belum dapat dimuat',
    errorBody: 'Data operasional tidak tersedia saat ini. Coba lagi; bila tetap gagal, periksa status koneksi di Kanal.',
    retry: 'Coba lagi',
    onboardingTitle: 'Siapkan agen Anda',
    onboardingBody: 'Lengkapi profil bisnis dan terbitkan agen. Setelah itu panggilan dan permintaan akan muncul di ringkasan ini.',
    onboardingCta: 'Lanjutkan penyiapan',
    onboardingStep: 'Langkah {done} dari {total}',
    emptyTitle: 'Belum ada percakapan',
    emptyBody: 'Angka akan terisi setelah panggilan atau chat pertama masuk. Anda bisa mencoba agen lebih dulu.',
    emptyCta: 'Uji agen',
  },
};
