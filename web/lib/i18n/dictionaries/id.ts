import { creditsToMinutes, creditsToReplies, PLANS_D24, TOPUPS_D24, TRIAL_D24 } from '@/lib/d24';
export type UseCasePage = {
  title: string;
  tagline: string;
  problemTitle: string;
  problemDesc: string;
  handles: string[];
  notHandles: string[];
  nextTitle: string;
  nextDesc: string;
  /** LANDING-V3-T3: contoh ringkasan permintaan (kartu TicketSummary) per industri. */
  ticket: { request: string; customer_name?: string; when?: string; party_size?: number; notes?: string };
};

export type Dictionary = {
  meta: { lang: string };
  navbar: {
    beranda: string;
    booking: string;
    caraKerja: string;
    industri: string;
    keamanan: string;
    harga: string;
    faq: string;
    login: string;
    dashboard: string;
    cta: string;
    ctaMobile: string;
    menuTitle: string;
    footnote: string;
  };
  hero: {
    title: string;
    /** Bagian `title` yang diberi animasi stabilo (harus persis ada di title; dijaga test). */
    highlight: string;
    desc: string;
    ctaPrimary: string;
    subNote: string;
    /** LANDING-V3-T1: beranda = demo dulu, trial kedua. Batas demo server 180 dtk. */
    ctaDemo: string;
    ctaTrial: string;
    ctaTrialNote: string;
    demoOffline: string;
    /** Asumsi contoh biaya staf di kalkulator. */
    note: string;
    noteLabel: string;
    calculationLabel: string;
  };
  /** LANDING-V2 — kalkulator dari angka pengunjung sendiri: hilang = pesanan × nilai × 4 minggu;
   *  hemat = hilang − harga Pro ({price}). `notWorth` bila hilang ≤ harga Pro. */
  /** LANDING-V3-T1: kerugian saja; satu-satunya angka hemat di halaman ada di hero. */
  calc: { title: string; missed: string; value: string; lost: string; perMonth: string; save: string; saveNote: string; notWorth: string };
  /** Kartu ringkasan: contoh di landing dan hasil roleplay demo (preview_ticket). */
  ticket: { title: string; titleFor: string; sample: string; name: string; when: string; party: string; partyUnit: string; notes: string; status: string };
  postCall: { ticketNote: string; noTicket: string; again: string };
  pillars: {
    title: string;
    call: { title: string; label: string; points: string[] };
    chat: { title: string; label: string; points: string[]; customer: string; reply: string; handoff: string };
    booking: {
      title: string;
      label: string;
      points: string[];
      sampleTitle: string;
      sampleDetail: string;
      autoLabel: string;
      staffLabel: string;
      sampleStatus: string;
    };
  };
  how: {
    title: string;
    steps: { n: string; title: string; desc: string }[];
  };
  mockup: {
    agentName: string;
    callLabel: string;
    quote: string;
    connected: string;
    scanHint: string;
    incoming: string;
  };
  security: {
    title: string;
    items: string[];
    cardDesc: string;
  };
  showcase: {
    playLabel: string;
    pauseLabel: string;
    testCall: string; language: Record<"en" | "id", string>;
    loading: string; fetchError: string; audioError: string; retry: string;
    missing: Record<"en" | "id", string>; position: string;
  };
  conversations: {
    sampleBadge: string;
    caller: string;
    agent: string;
    localeNote: string;
  };
  industries: {
    title: string;
    /** LANDING-V2 — ajakan memilih chip untuk memutar contoh panggilan. */
    pick: string;
    items: { slug: string; title: string; desc: string }[];
    ctaAll: string;
  };
  pricing: {
    title: string;
    subtitle: string;
    /** code = kode paket backend (plans.code / ?plan=) — tier hanya nama tampilan.
     *  price/annualPrice/credits/minutes null = Enterprise (harga khusus, hubungi tim).
     *  `usage` = kalimat manusia D-24 ("hingga X menit telepon atau Y balasan chat AI"). */
    tiers: { code: 'starter' | 'pro' | 'business' | 'enterprise'; tier: string; badge: string; price: number | null; annualPrice: number | null; credits: number | null; minutes: number | null; usage: string; features: string[]; soon: string[]; note: string | null; cta: string; highlight: boolean; trialBadge: string | null; trialNote: string | null; /** D-24 FOUNDING non-stacking — hanya Pro & Bisnis. */ founding: { monthly: number; annual: number } | null }[];
    soonLabel: string;
    customPrice: string;
    salesUrl: string;
    topup: string;
    topups: { code: 's' | 'm' | 'l'; price: number; credits: number; minutes: number }[];
    perMonth: string;
    perMonthSuffix: string;
    /** D-24 — siklus tagihan: tahunan = 12 siklus kuota 30 hari, bayar 10 bulan. */
    cycle: { label: string; monthly: string; annual: string; annualBadge: string; perYearBilled: string; billedMonthly: string; save: string; /** D-24 — akhiran harga tahunan & catatan siklus. */ perYearSuffix: string; annualNote: string };
    /** D-24 — pembanding biaya nyata (UMK Badung 2026, SK Gubernur Bali 1021/03-M/HK/2025). */
    anchor: string;
    /** D-24 — promo publik dari GET /api/billing/promo; angka slot selalu dari server. */
    promo: { name: string; title: string; titleOpen: string; slots: string; example: string; line: string; cta: string; note: string };
    agreeNotePrefix: string;
    agreeNoteTerms: string;
    agreeNoteJoiner: string;
    agreeNoteRefund: string;
    display: {
      launchUpdates: string; trial: string; choose: string;
      minutes: string; orReplies: string;
      first: { monthly: string; annual: string }; renewal: { monthly: string; annual: string };
      periodPrice: { monthly: string; annual: string }; trialAtLaunch: string;
      privacy: string;
      highlights: Record<'starter' | 'pro' | 'business' | 'enterprise', string[]>;
    };
  };
  faq: { title: string; items: { q: string; a: string }[] };
  cta: { title: string; landingTitle: string; desc: string; primary: string; secondary: string };
  footer: {
    brandDesc: string;
    cols: { h: string; ls: [string, string][] }[];
    copyright: string;
    tagline: string;
  };
  useCase: {
    eyebrow: string;
    indexTitle: string;
    indexSubtitle: string;
    backToAll: string;
    handlesLabel: string;
    notHandlesLabel: string;
    /** LANDING-V3-T3: catatan di bawah tombol demo hero dan judul section contoh. */
    demoNote: string;
    proofTitle: string;
    readMore: string;
    voiceSampleBadge: string;
    pages: {
      hospitality: UseCasePage;
      restoran: UseCasePage;
      klinik: UseCasePage;
      retail: UseCasePage;
      properti: UseCasePage;
      logistik: UseCasePage;
    };
  };
  pricingPage: {
    title: string;
    subtitle: string;
    demoLabel: string;
    compareTitle: string;
    featureLabel: string;
    calcTitle: string;
    calcDesc: string;
    calcLabel: string;
    calcUnit: string;
    calcPlanLabel: string;
    calcMonthlyLabel: string;
    calcTopupLabel: string;
    calcTopupNone: string;
    faqTitle: string;
    faq: { q: string; a: string }[];
  };
  comparePage: {
    eyebrow: string;
    title: string;
    subtitle: string;
    colFeature: string;
    colUs: string;
    colManual: string;
    colCallCenter: string;
    colChatbot: string;
    rows: { label: string; us: string; manual: string; callCenter: string; chatbot: string }[];
    honestTitle: string;
    honestDesc: string;
    honest: string[];
  };
  widget: {
    label: string;
    connect: string;
    connected: string;
    connecting: string;
    ended: string;
    idle: string;
    close: string;
    expand: string;
    mute: string;
    unmute: string;
    hangup: string;
    start: string;
    demo_note: string;
    error_mic: string;
    error_mic_missing: string;
    error_https: string;
    error_generic: string;
    drag: string;
    speakerAgent: string;
    speakerYou: string;
    tapToTalk: string;
    tapToTalkAgain: string;
    ctaTrial: string;
    ctaCallAgain: string;
    ctaTrialNote: string;
    ctaTrialHint: string;
  };
  languagePage: {
    title: string;
    subtitle: string;
    availableTitle: string;
    availableSubtitle: string;
    countLabel: string;
    /** LANDING-V3-T3: tiap bahasa memulai demo (konteks language). */
    tryHint: string;
    tryLabel: string;
    tryShort: string;
    regionNames: {
      all: string;
      latinAmerica: string;
      northAmerica: string;
      westernEurope: string;
      easternEurope: string;
      asiaPacific: string;
      india: string;
      brazil: string;
      korea: string;
      japan: string;
      china: string;
      middleEast: string;
    };
    cta: {
      contactSales: string;
      tryItOut: string;
    };
    navLabel: string;
  };
  bookingAddon: {
    badge: string;
    title: string;
    subtitle: string;
    stripBenefit: string;
    priceTag: string;
    points: string[];
    ctaDetail: string;
    ctaAction: string;
  };
  bookingPage: {
    metaTitle: string;
    metaDesc: string;
    heroTitle: string;
    heroDesc: string;
    ctaTrial: string;
    ctaDemo: string;
    ctaOpenApp: string;
    addonNote: string;
    flowTitle: string;
    flowSubtitle: string;
    steps: { n: string; title: string; desc: string }[];
    featuresTitle: string;
    featuresSubtitle: string;
    features: { title: string; desc: string }[];
    boardPreview: {
      placeName: string;
      capacity: string;
      autoRule: string;
      staffRule: string;
      slots: { time: string; guest: string; party: string; status: 'auto' | 'staff' }[];
      autoBadge: string;
      staffBadge: string;
    };
    faqTitle: string;
    faq: { q: string; a: string }[];
    closingTitle: string;
    closingDesc: string;
  };
};

export const dict: Dictionary = {
  meta: { lang: 'id' },
  navbar: {
    beranda: 'Beranda',
    booking: 'Booking Engine',
    caraKerja: 'Cara kerja',
    industri: 'Industri',
    keamanan: 'Keamanan',
    harga: 'Harga',
    faq: 'FAQ',
    login: 'Masuk',
    dashboard: 'Dashboard',
    cta: 'Coba 7 hari',
    ctaMobile: 'Coba gratis 7 hari',
    menuTitle: 'Menu',
    footnote: 'Tanpa kartu kredit · trial 300 kredit',
  },
  hero: {
    title: 'Hemat hingga Rp 10,3 juta tiap bulan.',
    highlight: 'Rp 10,3 juta',
    desc: 'Angkat telepon, balas chat, dan teruskan permintaan yang perlu ditangani tim.',
    ctaPrimary: 'Coba Gratis 7 Hari',
    subNote: 'Tanpa kartu kredit',
    ctaDemo: 'Bicara dengan demo',
    ctaTrial: 'Coba gratis 7 hari',
    ctaTrialNote: 'tanpa kartu kredit',
    demoOffline: 'Demo langsung sedang dimatikan sementara. Anda tetap bisa mencoba agennya lewat trial 7 hari.',
    note: 'Contoh biaya tiga shift dengan UMK Badung 2026 ({minimum} per shift), dikurangi Pro bulanan ({plan}), menghasilkan estimasi penghematan {saving} per bulan.',
    noteLabel: 'Contoh biaya staf',
    calculationLabel: 'Cara hitung',
  },
  calc: {
    title: 'Perkirakan nilai panggilan yang terlewat',
    missed: 'Pesanan yang hilang per minggu',
    value: 'Nilai 1 pesanan',
    lost: 'Perkiraan pendapatan yang terlewat',
    perMonth: 'tiap bulan',
    save: 'Dengan Voice Now, Anda hemat hingga',
    saveNote: 'Sudah dipotong biaya Voice Now Pro {price}/bulan.',
    notWorth: 'Angka ini masih di bawah biaya Voice Now Pro ({price}/bulan).',
  },
  ticket: {
    title: 'Ringkasan untuk tim Anda',
    titleFor: 'Ringkasan untuk tim {name}',
    sample: 'Contoh',
    name: 'Nama',
    when: 'Waktu',
    party: 'Jumlah',
    partyUnit: 'orang',
    notes: 'Catatan',
    status: 'Menunggu konfirmasi tim',
  },
  postCall: {
    ticketNote: 'Ringkasan seperti ini masuk ke dashboard tim Anda.',
    noTicket: 'Mau dengar agen menjadi resepsionis bisnis Anda? Bicara lagi dan minta main peran.',
    again: 'Bicara lagi',
  },
  pillars: {
    title: 'Satu resepsionis, tiga pekerjaan',
    call: {
      title: 'Mengangkat telepon',
      label: 'Semua paket',
      points: ['Menjawab jam buka, harga, lokasi', 'Mencatat booking untuk tim Anda', 'Menyambungkan ke tim bila perlu'],
    },
    chat: {
      title: 'Membalas chat',
      label: 'Paket Pro & Bisnis',
      points: ['Membalas chat kapan saja', 'Menanyakan detail booking satu per satu', 'Menyerahkan ke tim bila perlu'],
      customer: 'Halo, bisa pesan meja untuk 4 orang Sabtu malam?',
      reply: 'Bisa saya catat, Kak. Jam berapa rencananya?',
      handoff: 'Tim Anda yang mengonfirmasi',
    },
    booking: {
      title: 'Buat booking',
      label: 'Termasuk di Pro dan Bisnis',
      points: ['Bedakan tanya info, butuh staf, atau booking baru', 'Cek kapasitas kursi atau unit otomatis', 'Konfirmasi otomatis sesuai aturan tempat Anda'],
      sampleTitle: 'Aturan tempat Anda',
      sampleDetail: 'Meja 1 s.d. 4 orang otomatis AI, grup 5+ orang dicek staf.',
      autoLabel: 'AI otomatis',
      staffLabel: 'Persetujuan staf',
      sampleStatus: 'Masuk buku reservasi + pengingat WA',
    },
  },
  how: {
    title: 'Cara mulai',
    steps: [
      { n: '01', title: 'Hubungkan WhatsApp', desc: 'Pilih nomor WhatsApp Business Anda dan setujui akses di Meta.' },
      { n: '02', title: 'Ceritakan bisnis Anda', desc: 'Jam buka, harga, menu. Cukup sekali.' },
      { n: '03', title: 'Aktifkan agen', desc: 'Mulai menjawab panggilan dan chat sesuai fitur yang aktif.' },
    ],
  },
  mockup: {
    agentName: 'Voice Now Agent',
    callLabel: 'Panggilan WhatsApp · 00:47',
    quote: 'Baik Kak, meja untuk 4 orang Sabtu jam 19.00 sudah dicatat. Ada lagi yang bisa dibantu?',
    connected: 'Nomor terhubung',
    scanHint: 'Lanjutkan di Meta',
    incoming: 'Panggilan masuk',
  },
  security: {
    title: 'Aman untuk Anda dan pelanggan',
    items: [
      'Suara telepon tidak direkam',
      'Info bisnis hanya untuk menjawab pelanggan Anda',
      'Tidak pernah kirim pesan massal',
    ],
    cardDesc: 'Pemilik bisnis mengatur akses Voice Now ke nomor mereka melalui WhatsApp Business Platform dari Meta.',
  },
  showcase: {
    playLabel: 'Dengarkan contoh',
    pauseLabel: 'Jeda contoh',
    testCall: 'Panggilan uji',
    language: { en: 'Bahasa Inggris', id: 'Bahasa Indonesia' },
    loading: 'Memuat contoh panggilan…',
    fetchError: 'Contoh panggilan belum dapat dimuat.',
    audioError: 'Rekaman ini belum dapat diputar.',
    retry: 'Coba lagi',
    missing: { en: 'Rekaman bahasa Inggris belum ada.', id: 'Rekaman bahasa Indonesia belum ada.' },
    position: 'Progres pemutaran',
  },
  conversations: {
    sampleBadge: 'Contoh, bukan rekaman pelanggan',
    caller: 'Pelanggan',
    agent: 'Agen',
    localeNote: 'Transkrip dalam bahasa lain.',
  },
  industries: {
    title: 'Cocok untuk bisnis yang sering ditelepon',
    pick: 'Pilih bisnis Anda, lalu dengar contohnya.',
    items: [
      { slug: 'hospitality', title: 'Hotel, Villa & Homestay', desc: 'Tarif, fasilitas & info menginap, permintaan booking yang diteruskan ke staf, tamu asing yang menelepon di luar jam kerja.' },
      { slug: 'restoran', title: 'Restoran & Kafe', desc: 'Reservasi meja, jam buka, dan permintaan reservasi yang dicatat untuk tim.' },
      { slug: 'klinik', title: 'Klinik & Spa', desc: 'Jadwal praktik, kebijakan kunjungan, konfirmasi dan penjadwalan ulang appointment.' },
      { slug: 'retail', title: 'Retail & Toko', desc: 'Pertanyaan pesanan & info toko, permintaan yang dicatat untuk tim, dan kebijakan retur.' },
      { slug: 'properti', title: 'Properti & Agen', desc: 'Jadwal survei unit, kisaran harga sewa, dan pertanyaan lokasi.' },
      { slug: 'logistik', title: 'Logistik & Kurir', desc: 'Status pengiriman dan pertanyaan umum yang berulang setiap hari.' },
    ],
    ctaAll: 'Lihat semua contoh bisnis',
  },
  pricing: {
    title: 'Paket dan harga',
    subtitle:
      'Trial 7 hari: 300 kredit, hingga 15 menit telepon atau 300 balasan chat AI. Tanpa kartu kredit.',
    display: {
      launchUpdates: 'Kabar peluncuran',
      trial: '{credits} kredit sejak WhatsApp terhubung · tanpa kartu',
      choose: 'Pilih {plan}',
      minutes: 'Hingga {minutes} menit telepon',
      orReplies: 'atau {replies} balasan AI per siklus',
      first: { monthly: 'Bulan pertama', annual: 'Tahun pertama' },
      renewal: { monthly: 'Perpanjangan bulanan', annual: 'Perpanjangan tahunan' },
      periodPrice: { monthly: 'Harga bulanan', annual: 'Harga tahunan' },
      trialAtLaunch: 'Trial saat peluncuran · {days} hari sejak WhatsApp terhubung · {credits} kredit · tanpa kartu',
      privacy: 'Kebijakan Privasi',
      highlights: {
        starter: ['1 nomor WhatsApp Business', '2 panggilan bersamaan'],
        pro: ['Booking dan pengumpulan data', '3 panggilan bersamaan'],
        business: ['Booking multicabang', '5 panggilan bersamaan'],
        enterprise: ['Perjanjian tingkat layanan khusus'],
      },
    },
    tiers: [
      {
        code: 'starter',
        tier: 'Starter',
        badge: 'Mulai',
        price: PLANS_D24.starter.monthly,
        annualPrice: PLANS_D24.starter.annual,
        credits: PLANS_D24.starter.credits,
        minutes: creditsToMinutes(PLANS_D24.starter.credits),
        usage: 'Hingga 75 menit telepon atau 1.500 balasan chat AI, bebas campur',
        features: [
          'AI Voice + AI Inbox di 1 nomor WhatsApp Cloud API',
          'Maksimal 5 dokumen/URL knowledge base',
          'Tiket & eskalasi ke staf',
          '2 panggilan serentak',
          'Tanpa FOUNDING — promo hanya untuk Pro & Bisnis',
        ],
        soon: [],
        note: null,
        cta: 'Pilih Starter',
        highlight: false,
        trialBadge: null,
        trialNote: null,
        founding: null,
      },
      {
        code: 'pro',
        tier: 'Pro',
        badge: 'Pro',
        price: PLANS_D24.pro.monthly,
        annualPrice: PLANS_D24.pro.annual,
        credits: PLANS_D24.pro.credits,
        minutes: creditsToMinutes(PLANS_D24.pro.credits),
        usage: 'Hingga 275 menit telepon atau 5.500 balasan chat AI, bebas campur',
        features: [
          'Semua fitur Starter',
          'Hingga 2 channel (WhatsApp + siap Messenger/Instagram)',
          'VoiceNow Booking',
          'Maksimal 20 dokumen/URL knowledge base',
          'Analisis & Data Collection',
          'Template workflow',
          '3 panggilan serentak',
        ],
        soon: [],
        note: null,
        cta: 'Coba gratis 7 hari',
        highlight: true,
        trialBadge: 'FOUNDING −50%',
        trialNote: 'Trial 300 kredit · 7 hari · tanpa kartu kredit',
        founding: { monthly: 499500, annual: 5994000 },
      },
      {
        code: 'business',
        tier: 'Bisnis',
        badge: 'Volume tinggi',
        price: PLANS_D24.business.monthly,
        annualPrice: PLANS_D24.business.annual,
        credits: PLANS_D24.business.credits,
        minutes: creditsToMinutes(PLANS_D24.business.credits),
        usage: 'Hingga 1.000 menit telepon atau 20.000 balasan chat AI, bebas campur',
        features: [
          'Semua fitur Pro',
          'Panggilan dan chat di WhatsApp Business',
          'VoiceNow Booking + multi-cabang',
          'Instant Voice Cloning (suara brand)',
          'Webhook/API/CRM & knowledge base lanjutan',
          '5 panggilan serentak',
        ],
        soon: [],
        note: null,
        cta: 'Pilih Bisnis',
        highlight: false,
        trialBadge: 'FOUNDING −50%',
        trialNote: null,
        founding: { monthly: 1499500, annual: 17994000 },
      },
      {
        code: 'enterprise',
        tier: 'Enterprise',
        badge: 'Kebutuhan khusus',
        price: null,
        annualPrice: null,
        credits: null,
        minutes: null,
        usage: 'Kuota kredit, channel, dan SLA sesuai kebutuhan',
        features: [
          'Semua fitur Bisnis',
          'Kuota kredit sesuai kebutuhan',
          'Channel & panggilan serentak sesuai kebutuhan',
          'Dukungan prioritas dan SLA',
        ],
        soon: [],
        note: null,
        cta: 'Hubungi tim',
        highlight: false,
        trialBadge: null,
        trialNote: null,
        founding: null,
      },
    ],
    soonLabel: 'Segera hadir',
    customPrice: 'Harga khusus',
    salesUrl: 'https://wa.me/6289676949700?text=' + encodeURIComponent('Halo tim Voice Now, saya tertarik paket Enterprise.'),
    topup:
      'Top-up 90 hari, tanpa FOUNDING: Rp150.000 → 800 kredit (40 menit telepon), Rp500.000 → 3.000 kredit (150 menit), Rp1.000.000 → 6.500 kredit (325 menit).',
    topups: TOPUPS_D24.map(p => ({ ...p, minutes: creditsToMinutes(p.credits) })),
    perMonth: '/bln',
    perMonthSuffix: ' per bulan',
    cycle: { label: 'Siklus tagihan', monthly: 'Bulanan', annual: 'Tahunan', annualBadge: '2 bulan gratis', perYearBilled: 'ditagih {price}/tahun', billedMonthly: 'ditagih per bulan', save: 'Hemat {amount} per tahun', perYearSuffix: '/tahun', annualNote: '12 siklus kuota 30 hari — bayar 10 bulan.' },
    anchor: 'Pembanding: 3 shift resepsionis 24 jam di Badung = 3 × Rp3.791.002 (UMK 2026). Paket Pro Rp999.000/bulan — hemat Rp10,3 juta/bulan.',
    promo: {
      name: 'Founding Partner',
      title: 'Diskon {pct}% untuk {total} bisnis pertama',
      titleOpen: 'Diskon {pct}% untuk paket {plans}',
      slots: 'Sisa {n} slot',
      example: '{plan} tahunan',
      line: '{code} −{pct}%: {price} pembayaran pertama',
      cta: 'Lihat harga',
      note: 'Hanya Pro & Bisnis, hanya pembayaran pertama, 10 slot, dan tidak digabung dengan promo tahunan (non-stacking). Tidak berlaku untuk Starter maupun top-up.',
    },
    agreeNotePrefix: 'Dengan melakukan pembayaran, Anda menyetujui',
    agreeNoteTerms: 'Syarat & Ketentuan',
    agreeNoteJoiner: 'dan',
    agreeNoteRefund: 'Kebijakan Pengembalian Dana',
  },
  faq: {
    title: 'Pertanyaan yang sering diajukan',
    items: [
      {
        q: 'Apa itu Voice Now?',
        a: 'Resepsionis AI untuk WhatsApp bisnis Anda. Ia mengangkat telepon dan membalas chat pelanggan dari info bisnis yang Anda berikan, mencatat booking, lalu tim Anda yang mengonfirmasi.',
      },
      {
        q: 'Apakah bisa membalas chat juga?',
        a: 'Bisa. Semua paket berbayar, termasuk Starter, mencakup AI Inbox. Chat grup, status, dan broadcast tidak pernah dibuka, dan Anda bisa mengambil alih percakapan kapan saja.',
      },
      {
        q: 'Bagaimana cara menyambungkannya ke WhatsApp saya?',
        a: 'Dari dashboard, buka Meta Embedded Signup, pilih akun dan nomor WhatsApp bisnis, lalu tinjau dan berikan izin yang diperlukan. Ketersediaan panggilan dan chat mengikuti kelayakan nomor di Meta serta paket Anda.',
      },
      {
        q: 'Apakah telepon direkam?',
        a: 'Suara tidak direkam dan transkrip lengkap telepon tidak disimpan. Yang dicatat hanya ringkasan: nomor, waktu, durasi, dan pesanan atau keluhan yang disebut penelepon.',
      },
      {
        q: 'Apakah nomor saya berisiko diblokir WhatsApp?',
        a: 'Meta tetap dapat meninjau atau membatasi nomor pada WhatsApp Business Platform. Voice Now menangani percakapan masuk tanpa mengirim pesan massal. Tim kami membantu meninjau status akun dan memilih langkah pemulihan yang sesuai.',
      },
      {
        q: 'Berapa biayanya?',
        a: 'Starter Rp399.000/bulan (1.500 kredit, setara 75 menit telepon atau 1.500 balasan chat), Pro Rp999.000 (5.500 kredit, termasuk Booking dan Data Collection), Bisnis Rp2.999.000 (20.000 kredit, termasuk voice cloning dan multi-cabang). Satu kredit bisa dipakai untuk telepon atau chat, bebas campur. Bayar tahunan cukup 10 bulan, dan semua paket bisa dicoba gratis 7 hari dengan 300 kredit tanpa kartu kredit.',
      },
      {
        q: 'Apakah bisa langsung membuat booking?',
        a: 'Bisa. Dengan add-on Voice Now Booking (gratis selama Beta), AI mengecek kapasitas kursi atau unit, mengonfirmasi booking sesuai batas aturan Anda, dan meneruskan grup besar ke staf di papan reservasi.',
      },
    ],
  },
  cta: {
    title: 'Coba Voice Now',
    landingTitle: 'Jangan lewatkan pelanggan berikutnya',
    desc: 'Coba gratis 7 hari, tanpa kartu kredit.',
    primary: 'Coba Gratis 7 Hari',
    secondary: 'Coba demonya dulu',
  },
  footer: {
    brandDesc: 'Resepsionis AI untuk panggilan dan chat pelanggan melalui WhatsApp Business Platform.',
    cols: [
      {
        h: 'Produk',
        ls: [
          ['Coba gratis 7 hari', '/signup'],
          ['Voice Now Booking', '/booking'],
          ['Dashboard', '/dashboard'],
          ['Bahasa', '/language'],
        ],
      },
      {
        h: 'Use case',
        ls: [
          ['Hotel, Villa & Homestay', '/use-case/hospitality'],
          ['Restoran & Kafe', '/use-case/restoran'],
          ['Klinik & Spa', '/use-case/klinik'],
          ['Semua use case', '/use-case'],
        ],
      },
      {
        h: 'Bantuan',
        ls: [
          ['FAQ', '/#faq'],
          ['Keamanan & privasi', '/#keamanan'],
          ['Pengetahuan bisnis', '/knowledge'],
          ['Bantuan', '/support'],
          ['Syarat & Ketentuan', '/terms'],
          ['Kebijakan Privasi', '/privacy'],
        ],
      },
    ],
    copyright: 'Voice Now',
    tagline: 'Untuk bisnis yang pelanggannya menghubungi lewat WhatsApp',
  },
  useCase: {
    eyebrow: 'Use case',
    indexTitle: 'Enam jenis bisnis, satu masalah yang sama',
    indexSubtitle:
      'Pertanyaan yang masuk lewat telepon hampir selalu berulang. Yang berbeda cuma kosakatanya. Pilih yang paling dekat dengan bisnis Anda.',
    backToAll: 'Semua use case',
    handlesLabel: 'Yang agen tangani',
    notHandlesLabel: 'Yang tidak ditangani agen',
    demoNote: 'Agen jadi resepsionis Anda, Anda jadi pelanggannya.',
    proofTitle: 'Dari telepon ke ringkasan untuk tim',
    readMore: 'Lihat detail',
    voiceSampleBadge: 'Contoh suara',
    pages: {
      hospitality: {
        title: 'Hotel, Villa & Homestay',
        tagline:
          'Tamu menelepon saat resepsionis sedang mengantar tamu lain, atau jam dua pagi, dari zona waktu yang berbeda.',
        problemTitle: 'Pertanyaannya selalu sama. Yang tidak ada cuma orang yang bebas mengangkat.',
        problemDesc: 'Tamu menanyakan kamar, harga, dan check-in saat staf sibuk atau properti sudah tutup.',
        handles: [
          'Menyebut tarif, fasilitas, kebijakan',
          'Mencatat booking untuk staf',
          'Paham campuran Inggris-Indonesia',
          'Meneruskan ke staf bila perlu',
        ],
        notHandles: [
          'Pembayaran dan data kartu',
          'Diskon atau tawar harga',
          'Kalender PMS (belum terhubung)',
          'Menelepon calon tamu baru',
        ],
        nextTitle: 'Coba dengan informasi properti Anda sendiri',
        nextDesc: 'Isi tarif dan kebijakan Anda, lalu telepon nomornya sendiri.',
        ticket: { request: 'Reservasi kamar', customer_name: 'David', when: 'Sabtu sampai Minggu, 2 malam', party_size: 2, notes: 'Minta private pool villa' },
      },
      restoran: {
        title: 'Restoran & Kafe',
        tagline: 'Telepon berbunyi paling sering tepat saat jam makan malam, saat semua orang paling sibuk.',
        problemTitle: 'Reservasi yang hilang bukan karena penuh, tapi karena tidak terangkat.',
        problemDesc: 'Penelepon yang tidak diangkat saat jam makan malam langsung menelepon tempat lain.',
        handles: [
          'Mencatat reservasi meja untuk staf',
          'Menjawab jam buka, lokasi, parkir',
          '29 bahasa; Indonesia & Inggris teruji penuh',
          'Meneruskan ke tim bila perlu',
        ],
        notHandles: [
          'Pesanan berbayar (takeaway, delivery)',
          'Gabung meja atau ubah tata letak',
          'Menu di luar info Anda',
          'Membatalkan tanpa konfirmasi staf',
        ],
        nextTitle: 'Isi jam buka Anda, lalu uji sendiri',
        nextDesc: 'Telepon nomornya saat jam sibuk dan lihat reservasi yang tercatat.',
        ticket: { request: 'Booking meja', customer_name: 'Andi', when: 'Sabtu, 19.00', party_size: 4 },
      },
      klinik: {
        title: 'Klinik & Spa',
        tagline: 'Pasien menelepon untuk hal yang jawabannya sudah pasti: jadwal, harga tindakan, syarat kunjungan.',
        problemTitle: 'Resepsionis menghabiskan hari menjawab enam pertanyaan yang sama.',
        problemDesc: 'Tiap pertanyaan jadwal dan harga memutus resepsionis dari pasien di depannya.',
        handles: [
          'Menjawab jadwal, harga, syarat kunjungan',
          'Mencatat permintaan janji temu',
          'Menjelaskan kebijakan pembatalan',
        ],
        notHandles: [
          'Nasihat medis atau diagnosis',
          'Hasil pemeriksaan dan rekam medis',
          'Triase darurat (langsung ke staf)',
        ],
        nextTitle: 'Mulai dari jadwal praktik Anda',
        nextDesc: 'Isi jadwal dan daftar tindakan, lalu dengar sendiri jawabannya.',
        ticket: { request: 'Janji temu scaling', customer_name: 'Dewi', when: 'Jumat sore', notes: 'Pasien baru' },
      },
      retail: {
        title: 'Retail & Toko',
        tagline: 'Pertanyaan stok dan status pesanan datang sepanjang hari, jawabannya selalu pendek.',
        problemTitle: 'Pertanyaan pendek, tapi datang terus-menerus.',
        problemDesc: 'Tiap pertanyaan stok atau pesanan cuma 30 detik, tapi datang sepanjang hari.',
        handles: [
          'Menjawab info toko yang Anda isi',
          'Menjelaskan retur, tukar, garansi',
          'Mencatat permintaan untuk staf',
        ],
        notHandles: [
          'Pembayaran, refund, pembatalan',
          'Mengubah pesanan yang berjalan',
          'Tanggal kirim di luar info Anda',
        ],
        nextTitle: 'Mulai dari kebijakan toko Anda',
        nextDesc: 'Isi kebijakan retur, lalu uji dengan pertanyaan tersering.',
        ticket: { request: 'Tanya status pesanan', customer_name: 'Rina', when: 'Dipesan Senin', notes: 'Minta dikabari nomor resi' },
      },
      properti: {
        title: 'Properti & Agen',
        tagline: 'Calon penyewa menelepon di luar jam kantor, dan biasanya cuma sekali.',
        problemTitle: 'Calon penyewa jarang menelepon dua kali.',
        problemDesc: 'Kalau tidak diangkat, calon penyewa menghubungi listing sebelah tanpa Anda tahu.',
        handles: [
          'Menjawab kisaran harga dan lokasi',
          'Mencatat permintaan survei unit',
          'Menjawab fasilitas dan lingkungan',
        ],
        notHandles: [
          'Tawar harga atau komitmen sewa',
          'Urusan kontrak',
          'Taksiran harga properti',
        ],
        nextTitle: 'Mulai dari daftar unit Anda',
        nextDesc: 'Isi unit dan kisaran harganya; agen menjawab di luar jam kantor.',
        ticket: { request: 'Jadwal survei unit', customer_name: 'Budi', when: 'Kamis, 10.00', notes: 'Unit 2 kamar, sewa tahunan' },
      },
      logistik: {
        title: 'Logistik & Kurir',
        tagline: 'Satu pertanyaan, ribuan kali: paket saya sudah sampai mana.',
        problemTitle: 'Satu pertanyaan yang mengisi hampir seluruh saluran telepon.',
        problemDesc: 'Panggilan status kiriman memenuhi saluran, sehingga komplain dan paket rusak ikut mengantre.',
        handles: [
          'Menjawab status dari info Anda',
          'Menjelaskan area, estimasi, tarif',
          'Mencatat keluhan beserta nomor resi',
        ],
        notHandles: [
          'Ubah alamat atau batalkan kiriman',
          'Klaim ganti rugi atau asuransi',
          'Janji tiba di luar estimasi',
        ],
        nextTitle: 'Mulai dari pertanyaan yang paling sering masuk',
        nextDesc: 'Isi jangkauan area dan cara cek resi, lalu uji sendiri.',
        ticket: { request: 'Lacak kiriman', customer_name: 'Sari', when: 'Dikirim Selasa', notes: 'Paket ke Denpasar belum sampai' },
      },
    },
  },
  pricingPage: {
    title: 'Harga Voice Now',
    subtitle: 'Bandingkan paket telepon dan chat WhatsApp untuk bisnis Anda.',
    demoLabel: 'Tanya paket ke agen demo',
    compareTitle: 'Perbandingan paket',
    featureLabel: 'Yang Anda dapat',
    calcTitle: 'Estimasi biaya telepon',
    calcDesc: 'Harga bulanan reguler dan top-up.',
    calcLabel: 'Menit telepon per bulan',
    calcUnit: 'menit',
    calcPlanLabel: 'Paket',
    calcMonthlyLabel: 'Biaya bulanan',
    calcTopupLabel: 'Top-up',
    calcTopupNone: 'Tidak perlu top-up',
    faqTitle: 'Pertanyaan soal penagihan',
    faq: [
      {
        q: 'Kapan AI dijeda?',
        a: 'AI dijeda saat kredit atau trial habis. Tim tetap bisa membalas dari Inbox.',
      },
      {
        q: 'Kapan sisa kredit paket hangus?',
        a: 'Saat siklus kuota baru dimulai.',
      },
      {
        q: 'Bagaimana cara kerja trial gratis?',
        a: `Sekali per nomor WhatsApp. Hingga ${creditsToMinutes(TRIAL_D24.credits)} menit telepon atau ${creditsToReplies(TRIAL_D24.credits)} balasan AI. Tanpa tagihan otomatis.`,
      },
      {
        q: 'Apakah kredit bisa dipakai untuk telepon dan chat AI?',
        a: 'Keduanya memakai saldo paket yang sama.',
      },
      {
        q: 'Bisakah pindah paket di tengah jalan?',
        a: 'Paket baru mulai saat pembayaran diterima, tanpa prorata atau pengalihan sisa periode. Hubungi tim jika tersisa lebih dari 31 hari.',
      },
    ],
  },
  comparePage: {
    eyebrow: 'Perbandingan',
    title: 'Kapan Agen Suara Masuk Akal, dan Kapan Tidak',
    subtitle:
      'Empat cara menangani telepon masuk, dibandingkan apa adanya.',
    colFeature: '',
    colUs: 'Voice Now',
    colManual: 'Dijawab staf sendiri',
    colCallCenter: 'Call center alih daya',
    colChatbot: 'Chatbot teks',
    rows: [
      { label: 'Menjawab di luar jam kerja', us: 'Ya, tanpa tambahan biaya', manual: 'Perlu lembur atau sif malam', callCenter: 'Ya, dengan tarif malam', chatbot: 'Ya, tapi bukan lewat telepon' },
      { label: 'Menjawab panggilan suara', us: 'Ya', manual: 'Ya', callCenter: 'Ya', chatbot: 'Tidak' },
      { label: 'Waktu mulai menjawab', us: 'Dalam hitungan detik', manual: 'Secepat staf mengangkat', callCenter: 'Antrean, umumnya puluhan detik', chatbot: 'Instan, tapi teks' },
      { label: 'Tahu detail bisnis Anda', us: 'Dari informasi yang Anda isi', manual: 'Sepenuhnya', callCenter: 'Perlu pelatihan naskah', chatbot: 'Dari informasi yang Anda isi' },
      { label: 'Biaya saat panggilan sepi', us: 'Kuota tidak terpakai', manual: 'Gaji tetap berjalan', callCenter: 'Biaya minimum bulanan', chatbot: 'Rendah' },
      { label: 'Menangani lonjakan mendadak', us: 'Beberapa panggilan sekaligus', manual: 'Antre atau tak terjawab', callCenter: 'Ya, bila kapasitas dibeli', chatbot: 'Ya' },
      { label: 'Nuansa dan empati', us: 'Terbatas', manual: 'Paling baik', callCenter: 'Bervariasi', chatbot: 'Paling rendah' },
      { label: 'Penyiapan', us: 'Otorisasi nomor bisnis di Meta', manual: 'Perekrutan dan pelatihan', callCenter: 'Kontrak dan penyusunan naskah', chatbot: 'Jam sampai hari' },
    ],
    honestTitle: 'Kapan Voice Now bukan pilihan yang tepat',
    honestDesc:
      'Kami lebih suka Anda tahu ini sekarang daripada setelah berlangganan.',
    honest: [
      'Panggilan Anda jarang tetapi nilainya sangat besar. Angkat sendiri.',
      'Percakapan butuh empati, seperti keluhan berat atau negosiasi sensitif.',
      'Anda butuh nasihat medis, hukum, atau keuangan yang mengikat.',
      'Pelanggan Anda lebih suka mengetik. Chatbot teks lebih cocok.',
      'Anda butuh jaminan uptime kontraktual. Kami belum memberi SLA.',
    ],
  },
  widget: {
    label: 'Coba Panggilan Live',
    connect: 'Hubungkan',
    connected: 'Terhubung',
    connecting: 'Menghubungkan…',
    ended: 'Panggilan berakhir',
    idle: 'Siap',
    close: 'Tutup panel demo',
    expand: 'Buka panel demo',
    mute: 'Mute',
    unmute: 'Unmute',
    hangup: 'Tutup',
    start: 'Mulai panggilan',
    demo_note: 'Demo via browser. Gunakan headset untuk hasil terbaik.',
    error_mic: 'Akses mikrofon ditolak. Izinkan mikrofon di pengaturan browser.',
    error_mic_missing: 'Mikrofon tidak terdeteksi. Sambungkan mikrofon lalu muat ulang halaman.',
    error_https: 'Panggilan live butuh koneksi aman (HTTPS).',
    error_generic: 'Panggilan gagal tersambung. Coba lagi sebentar.',
    drag: 'Geser untuk memindahkan',
    speakerAgent: 'Agen',
    speakerYou: 'Anda',
    tapToTalk: 'Ketuk untuk mencoba bicara dengan Voice Now',
    tapToTalkAgain: 'Ketuk untuk bicara lagi',
    ctaTrial: 'Mulai Trial 7 Hari',
        ctaCallAgain: 'Panggil Demo Lagi',
    ctaTrialNote: 'Gratis 7 hari · tanpa kartu kredit',
    ctaTrialHint: 'Buka pendaftaran, panggilan berakhir',
  },
  languagePage: {
    title: 'Suara AI untuk setiap bahasa',
    subtitle:
      '29 bahasa. Indonesia dan Inggris sudah kami uji penuh.',
    availableTitle: 'Bahasa yang tersedia',
    availableSubtitle: 'Pilih wilayah untuk menyaring daftar bahasa.',
    countLabel: '{n} bahasa',
    tryHint: 'Pilih bahasa, lalu sapa agen dalam bahasa itu.',
    tryLabel: 'Coba bicara dalam bahasa {lang}',
    tryShort: 'Coba',
    regionNames: {
      all: 'Semua',
      latinAmerica: 'Amerika Latin',
      northAmerica: 'Amerika Utara',
      westernEurope: 'Eropa Barat',
      easternEurope: 'Eropa Timur',
      asiaPacific: 'Asia Pasifik',
      india: 'India',
      brazil: 'Brazil',
      korea: 'Korea',
      japan: 'Jepang',
      china: 'Tiongkok',
      middleEast: 'Timur Tengah',
    },
    cta: {
      contactSales: 'Hubungi tim penjualan',
      tryItOut: 'Coba sekarang',
    },
    navLabel: 'Bahasa',
  },
  bookingAddon: {
    badge: 'Pro, Bisnis, dan trial yang memenuhi syarat',
    title: 'Voice Now Booking',
    subtitle: 'Jadwal otomatis, batas kapasitas AI, dan pengingat WhatsApp dalam satu papan.',
    stripBenefit: 'Jadwal dan kapasitas reservasi',
    priceTag: 'Gratis selama Beta',
    points: [
      'Cek kapasitas otomatis',
      'AI otomatis vs cek staf',
      'Pengingat WhatsApp H-1',
    ],
    ctaDetail: 'Lihat Booking',
    ctaAction: 'Mulai Trial 7 Hari',
  },
  bookingPage: {
    metaTitle: 'Voice Now Booking: Jawab Panggilan, Langsung Jadi Jadwal',
    metaDesc: 'Add-on booking engine untuk Voice Now. Cek kapasitas otomatis, buat reservasi dari WhatsApp, dan kirim pengingat tamu.',
    heroTitle: 'Panggilan masuk, langsung jadi booking.',
    heroDesc: 'AI menjawab tanya, mengecek kursi, dan mengisi jadwal Anda.',
    ctaTrial: 'Mulai Trial 7 Hari',
    ctaDemo: 'Bicara dengan demo',
    ctaOpenApp: 'Buka Voice Now Booking',
    addonNote: 'Gratis selama masa Beta untuk pengguna Voice Now.',
    flowTitle: 'Lihat cara AI menangani setiap tamu',
    flowSubtitle: 'Pilih skenario untuk melihat pesan tamu dan perubahan papan jadwal.',
    steps: [
      { n: '01', title: 'Tanya info', desc: 'Tamu menanyakan jam buka atau lokasi. AI menjawab langsung dari info bisnis Anda.' },
      { n: '02', title: 'Booking otomatis', desc: 'Tamu pesan untuk 2 orang. Kapasitas cukup, AI langsung mencatat ke jadwal.' },
      { n: '03', title: 'Grup ke staf', desc: 'Tamu pesan untuk 8 orang. Sistem menahan jadwal untuk persetujuan staf.' },
    ],
    featuresTitle: 'Aturan tempat Anda yang menentukan',
    featuresSubtitle: 'Sesuaikan durasi, batas tamu AI, dan pengingat WhatsApp dalam hitungan menit.',
    features: [
      { title: 'Durasi pasti atau estimasi duduk', desc: 'Pilih blok waktu tetap atau perkiraan durasi untuk kafe dan restoran.' },
      { title: 'AI otomatis vs persetujuan staf', desc: 'Tentukan batas orang yang langsung dikonfirmasi AI dan kapan staf turun tangan.' },
      { title: 'Per unit atau total kursi', desc: 'Kelola berdasarkan nomor meja, ruangan, atau total kapasitas bersamaan.' },
      { title: 'Pengingat WhatsApp otomatis', desc: 'Kirim konfirmasi dan pengingat H-1 ke tamu sebelum jadwal tiba.' },
    ],
    boardPreview: {
      placeName: 'Kafe & Resto Senja',
      capacity: '48 kursi tersedia',
      autoRule: '1 s.d. 4 orang',
      staffRule: '5+ orang',
      autoBadge: 'AI otomatis',
      staffBadge: 'Cek staf',
      slots: [
        { time: '18:00', guest: 'Rina Kusuma', party: '2 orang, Meja reguler', status: 'auto' },
        { time: '19:00', guest: 'Dimas Pratama', party: '4 orang, Indoor', status: 'auto' },
        { time: '19:30', guest: 'Nadia & Tim', party: '8 orang, Acara', status: 'staff' },
      ],
    },
    faqTitle: 'Pertanyaan umum',
    faq: [
      {
        q: 'Apakah ini add-on untuk Voice Now?',
        a: 'Ya. Voice Now Booking aktif sebagai add-on di akun Voice Now dan gratis selama masa Beta.',
      },
      {
        q: 'Apakah staf tetap punya kontrol?',
        a: 'Ya. Anda menentukan batas jumlah tamu untuk AI; grup besar atau permintaan khusus selalu menunggu staf.',
      },
      {
        q: 'Di mana tim melihat jadwalnya?',
        a: 'Semua reservasi dan status tamu tampil di papan operasional di halaman booking Anda.',
      },
    ],
    closingTitle: 'Siap ubah telepon masuk jadi jadwal terisi?',
    closingDesc: 'Mulai trial gratis 7 hari Voice Now dan aktifkan Booking Engine.',
  },
};

export default dict;
