/**
 * Konten editorial halaman perbandingan dan panduan (SEO-02).
 *
 * Ditempatkan di modul sendiri, bukan di kamus UI: ini teks panjang yang dimiliki
 * satu halaman, seperti halaman /security dan /support yang juga menulis isinya
 * sendiri. Kamus tetap menjadi sumber untuk label UI dan katalog harga.
 *
 * Aturan isi (jangan dilanggar saat mengedit):
 * - Setiap pernyataan tentang produk lain harus berasal dari halaman resmi
 *   vendor dan menyebut tanggal akses.
 * - "Tidak ditemukan di halaman yang diperiksa" BUKAN "tidak didukung".
 * - Tidak ada klaim "termurah", "satu-satunya", atau "terbaik" tanpa uji
 *   independen. Yang tidak diuji ditulis sebagai tidak diuji.
 * - Angka Voice Now dibaca dari halaman publik kita sendiri; bila katalog
 *   berubah, ubah juga di sini pada perubahan yang sama (dijaga tes).
 */

export type Locale = 'id' | 'en';
export type CompetitorSlug = 'cekat-ai' | 'respond-io';

export type SourceRef = { label: string; url: string };

export type ComparisonContent = {
  metaTitle: string;
  metaDescription: string;
  eyebrow: string;
  title: string;
  subtitle: string;
  summary: string[];
  fitTitle: string;
  fitThem: { title: string; points: string[] };
  fitUs: { title: string; points: string[] };
  tableTitle: string;
  tableNote: string;
  columnUs: string;
  columnThem: string;
  rows: { label: string; us: string; them: string }[];
  unknownTitle: string;
  unknowns: string[];
  verifyTitle: string;
  verify: string[];
  ctaTitle: string;
  ctaDesc: string;
  ctaPrimary: string;
  ctaSecondary: string;
  sourcesTitle: string;
  sources: SourceRef[];
  accessed: string;
};

export type GuideSection = { title: string; points: { title: string; desc: string }[] };

export type GuideContent = {
  metaTitle: string;
  metaDescription: string;
  eyebrow: string;
  title: string;
  subtitle: string;
  sections: GuideSection[];
  closeTitle: string;
  closePoints: string[];
  ctaTitle: string;
  ctaDesc: string;
  ctaPrimary: string;
  ctaSecondary: string;
  updated: string;
};

const CEKAT_SOURCES: SourceRef[] = [
  { label: 'Cekat.AI: WhatsApp Call AI', url: 'https://cekat.ai/fitur/whatsapp-call-ai' },
  { label: 'Cekat.AI: Harga', url: 'https://cekat.ai/harga' },
  { label: 'Cekat.AI: FAQ', url: 'https://cekat.ai/faq' },
];

const RESPOND_SOURCES: SourceRef[] = [
  { label: 'respond.io: AI Skill: Handle Calls', url: 'https://respond.io/help/ai-skills/ai-skill-handle-calls' },
  { label: 'respond.io: Pricing', url: 'https://respond.io/pricing' },
];

const CEKAT: Record<Locale, ComparisonContent> = {
  id: {
    metaTitle: 'Voice Now vs Cekat.AI: panggilan WhatsApp, dijawab atau diringkas?',
    metaDescription:
      'Cekat.AI merangkum panggilan WhatsApp dengan AI; Voice Now mengangkat panggilannya. Perbandingan jujur per 12 November 2026: fitur, harga, satuan biaya, dan hal yang belum diketahui.',
    eyebrow: 'Perbandingan',
    title: 'Voice Now dan Cekat.AI: panggilan yang dijawab, bukan hanya yang diringkas',
    subtitle:
      'Dua produk ini sama-sama menyentuh panggilan WhatsApp, tetapi mengerjakan bagian yang berbeda.',
    summary: [
      'Halaman fitur Cekat.AI (dibuka 12 November 2026) menjelaskan WhatsApp Call + AI sebagai ringkasan panggilan: AI menulis ringkasan dan langkah berikutnya setelah panggilan terjadi.',
      'Voice Now mengangkat panggilannya: agen suara menjawab dari informasi bisnis Anda dan mencatat permintaan seperti reservasi untuk tim.',
    ],
    fitTitle: 'Kapan masing-masing lebih masuk akal',
    fitThem: {
      title: 'Cekat.AI lebih masuk akal bila',
      points: [
        'Anda terutama butuh otomatisasi chat di banyak kanal dalam satu inbox.',
        'Anda butuh CRM, broadcast, dan atribusi iklan menyatu dengan percakapan tim sales.',
        'Anda ingin panggilan tetap diangkat manusia, tetapi setiap panggilan otomatis diringkas dan diberi langkah lanjut.',
        'Anda mencari mitra resmi Meta Business Partner dengan basis pelanggan besar dan modul order.',
      ],
    },
    fitUs: {
      title: 'Voice Now lebih masuk akal bila',
      points: [
        'Masalah Anda adalah panggilan yang tidak terangkat, bukan chat yang lambat dibalas.',
        'Anda ingin penelepon dilayani dengan suara, bukan menunggu balasan teks.',
        'Anda butuh permintaan reservasi atau meja tercatat tanpa menambah shift resepsionis.',
        'Anda ingin harga rupiah per menit yang tampil di halaman harga, bukan penawaran lewat tim sales.',
      ],
    },
    tableTitle: 'Perbandingan berdasarkan halaman publik',
    tableNote:
      'Harga dan fitur berubah. Angka di bawah berasal dari halaman resmi yang kami akses pada 12 November 2026, bukan dari uji coba produk.',
    columnUs: 'Voice Now',
    columnThem: 'Cekat.AI',
    rows: [
      {
        label: 'Cara menangani panggilan WhatsApp',
        us: 'Agen suara AI mengangkat panggilan, menjawab pertanyaan, dan mencatat permintaan.',
        them: 'Panggilan diterima di platform; AI menulis ringkasan, poin kunci, dan langkah berikutnya.',
      },
      {
        label: 'Bahasa lisan',
        us: '29 bahasa; Indonesia dan Inggris teruji penuh.',
        them: 'Agen chat diklaim multibahasa. Dukungan bahasa untuk panggilan suara tidak dinyatakan di halaman yang kami periksa.',
      },
      {
        label: 'Kanal',
        us: 'WhatsApp, untuk panggilan dan chat.',
        them: 'WhatsApp, Instagram, TikTok, Messenger, Telegram, web chat, dan email.',
      },
      {
        label: 'CRM dan pipeline',
        us: 'Belum ada. Konektor CRM, POS, dan PMS masih berstatus segera hadir.',
        them: 'Termasuk dalam platform pada paket tertentu.',
      },
      {
        label: 'Satuan biaya',
        us: 'Menit pemakaian per paket, ditambah top-up bila kuota habis.',
        them: 'Paket berdasarkan jumlah WABA, MAU, AI credit, dan seat.',
      },
      {
        label: 'Harga publik',
        us: 'Starter Rp399.000 (1.500 kredit), Pro Rp999.000 (5.500 kredit), dan Bisnis Rp2.999.000 (20.000 kredit) per bulan. Tahunan dibayar 10 bulan untuk 12 bulan.',
        them: 'Tidak dipublikasikan di halaman harga. Penawaran lewat tim sales dan di luar PPN.',
      },
      {
        label: 'Uji coba',
        us: '7 hari, 50 menit telepon, tanpa kartu kredit.',
        them: '14 hari menurut FAQ resmi.',
      },
      {
        label: 'Jumlah nomor dan pengguna',
        us: 'Satu nomor. Multi-nomor dan akses banyak pengguna masih segera hadir.',
        them: 'Beberapa WABA dan seat sesuai paket.',
      },
    ],
    unknownTitle: 'Yang belum kami ketahui',
    unknowns: [
      'Apakah Cekat.AI punya agen suara yang benar-benar menjawab panggilan. Kami tidak menemukannya di halaman fitur, harga, dan FAQ yang diperiksa; itu belum tentu berarti tidak tersedia.',
      'Angka harga Cekat.AI dalam rupiah, batas menit panggilan, dan biaya tambahan per kanal.',
      'Kualitas percakapan bahasa Indonesia kedua produk. Kami tidak menjalankan uji independen, dan klaim vendor bukan hasil pengujian.',
    ],
    verifyTitle: 'Cara memeriksa sendiri sebelum memilih',
    verify: [
      'Minta satu panggilan percobaan nyata ke nomor Anda, bukan rekaman demo.',
      'Tanyakan siapa yang mengangkat: AI atau manusia, dan apa yang terjadi bila AI tidak yakin.',
      'Minta rincian unit tagihan: per menit, per kredit, atau per kontak aktif bulanan, termasuk biaya Meta dan pajak.',
      'Tanyakan batas hari ini versus roadmap: berapa nomor, berapa pengguna, integrasi apa yang benar-benar aktif.',
      'Catat berapa permintaan yang berhasil tercatat dari 10 panggilan uji, bukan seberapa halus suaranya.',
    ],
    ctaTitle: 'Uji sendiri, jangan percaya tabel',
    ctaDesc: 'Demo Voice Now bisa Anda telepon tanpa mendaftar. Bandingkan hasilnya dengan catatan Anda sendiri.',
    ctaPrimary: 'Coba demo suara',
    ctaSecondary: 'Lihat harga',
    sourcesTitle: 'Sumber',
    sources: CEKAT_SOURCES,
    accessed: 'Diakses 12 November 2026.',
  },
  en: {
    metaTitle: 'Voice Now vs Cekat.AI: WhatsApp calls answered or summarized?',
    metaDescription:
      'Cekat.AI summarizes WhatsApp calls with AI; Voice Now answers them. An honest comparison as of 12 November 2026: features, pricing, billing units, and what is still unknown.',
    eyebrow: 'Comparison',
    title: 'Voice Now and Cekat.AI: a call that is answered, not only summarized',
    subtitle:
      'Both products touch WhatsApp calls, but they work on different parts of the job.',
    summary: [
      'The Cekat.AI feature page (opened 12 November 2026) describes WhatsApp Call + AI as call summarization: AI writes the summary and next step after the call happens.',
      'Voice Now answers the call itself: a voice agent replies from your business information and records requests such as reservations for your team.',
    ],
    fitTitle: 'When each option makes more sense',
    fitThem: {
      title: 'Cekat.AI makes more sense when',
      points: [
        'You mainly need chat automation across many channels in one inbox.',
        'You need CRM, broadcasts, and ad attribution joined to your sales conversations.',
        'You want humans to keep answering calls, but every call summarized and given a next step automatically.',
        'You want an official Meta Business Partner with a large customer base and order modules.',
      ],
    },
    fitUs: {
      title: 'Voice Now makes more sense when',
      points: [
        'Your problem is calls that go unanswered, not chats that are slow to reply.',
        'You want the caller served by voice instead of waiting for a text reply.',
        'You need reservation or table requests recorded without adding a reception shift.',
        'You want rupiah pricing per minute shown on the pricing page, not a sales quote.',
      ],
    },
    tableTitle: 'Comparison based on public pages',
    tableNote:
      'Prices and features change. The figures below come from official pages we accessed on 12 November 2026, not from hands-on testing.',
    columnUs: 'Voice Now',
    columnThem: 'Cekat.AI',
    rows: [
      {
        label: 'WhatsApp call handling',
        us: 'An AI voice agent answers the call, replies, and records the request.',
        them: 'The call is taken in-platform; AI writes the summary, key points, and next step.',
      },
      {
        label: 'Spoken languages',
        us: '29 languages; Indonesian and English fully tested.',
        them: 'The chat agent is described as multilingual. Spoken-language support for calls is not stated on the pages we checked.',
      },
      {
        label: 'Channels',
        us: 'WhatsApp, for calls and chat.',
        them: 'WhatsApp, Instagram, TikTok, Messenger, Telegram, web chat, and email.',
      },
      {
        label: 'CRM and pipeline',
        us: 'Not available. CRM, POS, and PMS connectors are listed as coming soon.',
        them: 'Included in the platform on certain plans.',
      },
      {
        label: 'Billing unit',
        us: 'Usage minutes per plan, plus top-ups when the quota runs out.',
        them: 'Plans sized by WABA count, MAU, AI credits, and seats.',
      },
      {
        label: 'Public pricing',
        us: 'Starter Rp399,000 (1,500 credits), Pro Rp999,000 (5,500 credits), and Business Rp2,999,000 (20,000 credits) per month. Annual is billed as 10 months for 12.',
        them: 'Not published on the pricing page. Quoted by the sales team, excluding VAT.',
      },
      {
        label: 'Trial',
        us: '7 days, 50 calling minutes, no credit card.',
        them: '14 days according to the official FAQ.',
      },
      {
        label: 'Numbers and users',
        us: 'One number. Multi-number and multi-user access are still coming soon.',
        them: 'Multiple WABAs and seats depending on the plan.',
      },
    ],
    unknownTitle: 'What we do not know',
    unknowns: [
      'Whether Cekat.AI has a voice agent that actually answers calls. We did not find one in the feature, pricing, and FAQ pages we checked; that does not mean it is unavailable.',
      'Cekat.AI rupiah prices, call-minute limits, and per-channel add-on fees.',
      'Spoken Indonesian quality for either product. We ran no independent test, and vendor claims are not test results.',
    ],
    verifyTitle: 'How to check before choosing',
    verify: [
      'Ask for a real trial call to your own number, not a demo recording.',
      'Ask who answers: AI or a human, and what happens when the AI is unsure.',
      'Ask for the billing unit: per minute, per credit, or per monthly active contact, including Meta fees and tax.',
      'Ask what is live today versus roadmap: how many numbers, how many users, which integrations actually work.',
      'Count how many requests were recorded out of 10 test calls, not how smooth the voice sounded.',
    ],
    ctaTitle: 'Test it yourself, do not trust the table',
    ctaDesc: 'You can call the Voice Now demo without signing up. Compare the results with your own notes.',
    ctaPrimary: 'Try the voice demo',
    ctaSecondary: 'See pricing',
    sourcesTitle: 'Sources',
    sources: CEKAT_SOURCES,
    accessed: 'Accessed 12 November 2026.',
  },
};

const RESPOND: Record<Locale, ComparisonContent> = {
  id: {
    metaTitle: 'Voice Now vs respond.io: agen suara WhatsApp untuk bisnis kecil',
    metaDescription:
      'respond.io menjawab panggilan WhatsApp lewat AI Skill di paket Advanced ke atas dan menagih per kontak aktif. Voice Now menagih per menit dan menghubungkan nomor melalui Meta Embedded Signup.',
    eyebrow: 'Perbandingan',
    title: 'Voice Now dan respond.io: satu nomor warung versus satu platform tim',
    subtitle:
      'respond.io adalah platform omnichannel besar dengan agen suara di paket atas. Voice Now sengaja sempit: panggilan WhatsApp dengan harga rupiah per menit.',
    summary: [
      'Dokumentasi respond.io (diakses 12 November 2026) menyebut AI Skill Handle Calls dapat mengangkat panggilan masuk, menjawab, mentransfer ke manusia, dan menutup panggilan, khusus paket Advanced ke atas.',
      'Voice Now berfokus pada panggilan WhatsApp dengan harga rupiah per menit dan satu nomor bisnis per akun. Pemilik menghubungkan nomor ke WhatsApp Business Platform melalui Meta Embedded Signup. Voice Now belum menyediakan CRM, workflow builder, atau multi-nomor.',
    ],
    fitTitle: 'Kapan masing-masing lebih masuk akal',
    fitThem: {
      title: 'respond.io lebih masuk akal bila',
      points: [
        'Anda mengelola banyak kanal dan banyak anggota tim dalam satu platform dengan routing dan laporan.',
        'Anda butuh workflow otomatis, integrasi API, Zapier atau Make, dan laporan lanjutan.',
        'Anda bersedia memakai paket Advanced ke atas dan menagih dalam dolar Amerika.',
        'Anda sudah punya tim customer service, bukan satu orang yang merangkap resepsionis.',
      ],
    },
    fitUs: {
      title: 'Voice Now lebih masuk akal bila',
      points: [
        'Anda bisnis kecil yang butuh penelepon dijawab, bukan platform baru.',
        'Anda ingin biaya rupiah dengan kuota menit yang jelas.',
        'Anda hanya butuh satu nomor WhatsApp dan tidak ingin menyiapkan workflow.',
        'Anda ingin mencoba 7 hari tanpa kartu kredit dan tanpa integrasi apa pun.',
      ],
    },
    tableTitle: 'Perbandingan berdasarkan halaman publik',
    tableNote:
      'Harga dan ketersediaan fitur berubah. Angka di bawah berasal dari halaman resmi yang kami akses pada 12 November 2026, bukan dari uji coba produk.',
    columnUs: 'Voice Now',
    columnThem: 'respond.io',
    rows: [
      {
        label: 'Panggilan WhatsApp dengan AI',
        us: 'Ya, ini fokus utama produk.',
        them: 'Ya, sebagai AI Skill. Menurut dokumentasinya, hanya paket Advanced ke atas yang dapat memakainya di percakapan nyata.',
      },
      {
        label: 'Kanal panggilan',
        us: 'WhatsApp.',
        them: 'WhatsApp, Facebook Messenger, dan Telnyx VoIP.',
      },
      {
        label: 'Bahasa',
        us: '29 bahasa; Indonesia dan Inggris teruji penuh.',
        them: '32 bahasa lewat ElevenLabs Flash v2.5, default Inggris, dengan deteksi bahasa otomatis.',
      },
      {
        label: 'Satuan biaya',
        us: 'Kredit terpadu per paket 1.500, 5.500, atau 20.000 per siklus 30 hari, ditambah top-up 800/3.000/6.500 kredit.',
        them: 'Paket bulanan atau tahunan berdasarkan kontak aktif bulanan (MAC).',
      },
      {
        label: 'Harga publik',
        us: 'Rp399.000, Rp999.000, dan Rp2.999.000 per bulan. Tahunan dibayar 10 bulan untuk 12 bulan.',
        them: 'Starter US$99/bln, Growth US$199/bln, Advanced US$349/bln. Penanganan panggilan butuh Advanced ke atas.',
      },
      {
        label: 'Uji coba',
        us: '7 hari, 50 menit telepon, tanpa kartu kredit.',
        them: 'Uji coba gratis tersedia. Durasinya tidak kami pastikan dari halaman yang dibaca.',
      },
      {
        label: 'CRM, workflow, API',
        us: 'Belum ada. Konektor CRM, POS, dan PMS masih segera hadir.',
        them: 'Tersedia pada paket tertentu, termasuk workflow, laporan lanjutan, Zapier/Make, dan developer API.',
      },
      {
        label: 'Jumlah nomor',
        us: 'Satu nomor. Multi-nomor masih segera hadir.',
        them: 'Beberapa workspace dan nomor sesuai paket.',
      },
    ],
    unknownTitle: 'Yang belum kami ketahui',
    unknowns: [
      'Tarif respond.io dalam rupiah untuk pelanggan Indonesia, termasuk pajak dan biaya kanal.',
      'Batas menit atau durasi panggilan pada AI Skill Handle Calls, dan biaya tambahan per panggilan.',
      'Kualitas bahasa Indonesia untuk panggilan suara. Dokumentasi menyebut cakupan bahasa, bukan hasil uji.',
      'Durasi uji coba gratis respond.io.',
    ],
    verifyTitle: 'Cara memeriksa sendiri sebelum memilih',
    verify: [
      'Minta satu panggilan percobaan nyata ke nomor Anda, bukan rekaman demo.',
      'Tanyakan paket minimum yang benar-benar boleh memakai penanganan panggilan di percakapan nyata.',
      'Minta rincian unit tagihan dan apa yang dihitung sebagai kontak aktif, termasuk biaya Meta dan pajak.',
      'Tanyakan batas bahasa Indonesia: apakah model mendukungnya secara optimalkan atau hanya secara teknis.',
      'Catat berapa permintaan yang berhasil tercatat dari 10 panggilan uji, bukan seberapa halus suaranya.',
    ],
    ctaTitle: 'Uji sendiri, jangan percaya tabel',
    ctaDesc: 'Demo Voice Now bisa Anda telepon tanpa mendaftar. Bandingkan hasilnya dengan catatan Anda sendiri.',
    ctaPrimary: 'Coba demo suara',
    ctaSecondary: 'Lihat harga',
    sourcesTitle: 'Sumber',
    sources: RESPOND_SOURCES,
    accessed: 'Diakses 12 November 2026.',
  },
  en: {
    metaTitle: 'Voice Now vs respond.io: WhatsApp voice agents for small business',
    metaDescription:
      'respond.io answers WhatsApp calls through an AI Skill on Advanced plans and bills per active contact. Voice Now bills per minute and connects numbers through Meta Embedded Signup.',
    eyebrow: 'Comparison',
    title: 'Voice Now and respond.io: one number versus one team platform',
    subtitle:
      'respond.io is a large omnichannel platform with voice agents on its upper plans. Voice Now is deliberately narrow: WhatsApp calls priced in rupiah per minute.',
    summary: [
      'respond.io documentation (accessed 12 November 2026) states that the Handle Calls AI Skill can answer inbound calls, reply, transfer to a human, and end the call, on Advanced plans and above.',
      'Voice Now focuses on WhatsApp calls priced in rupiah per minute, with one business number per account. The owner connects the number to the WhatsApp Business Platform through Meta Embedded Signup. Voice Now does not offer a CRM, a workflow builder, or multiple numbers.',
    ],
    fitTitle: 'When each option makes more sense',
    fitThem: {
      title: 'respond.io makes more sense when',
      points: [
        'You manage many channels and many teammates in one platform with routing and reporting.',
        'You need automated workflows, API, Zapier or Make integrations, and advanced reports.',
        'You are ready for Advanced plans and billing in US dollars.',
        'You already have a customer service team, not one person doubling as receptionist.',
      ],
    },
    fitUs: {
      title: 'Voice Now makes more sense when',
      points: [
        'You run a small business and need callers answered, not a new platform.',
        'You want rupiah pricing with a clear minute quota.',
        'You only need one WhatsApp number and do not want to build workflows.',
        'You want a 7-day trial with no credit card and no integrations.',
      ],
    },
    tableTitle: 'Comparison based on public pages',
    tableNote:
      'Prices and feature availability change. The figures below come from official pages we accessed on 12 November 2026, not from hands-on testing.',
    columnUs: 'Voice Now',
    columnThem: 'respond.io',
    rows: [
      {
        label: 'WhatsApp calls with AI',
        us: 'Yes, this is the core of the product.',
        them: 'Yes, as an AI Skill. Per its documentation, only Advanced plans and above can use it in live conversations.',
      },
      {
        label: 'Calling channels',
        us: 'WhatsApp.',
        them: 'WhatsApp, Facebook Messenger, and Telnyx VoIP.',
      },
      {
        label: 'Languages',
        us: '29 languages; Indonesian and English fully tested.',
        them: '32 languages through ElevenLabs Flash v2.5, English by default, with automatic language detection.',
      },
      {
        label: 'Billing unit',
        us: 'Usage minutes on 200, 800, or 3,000 minute plans, plus top-ups.',
        them: 'Monthly or annual plans based on monthly active contacts (MAC).',
      },
      {
        label: 'Public pricing',
        us: 'Rp399,000, Rp999,000, and Rp2,999,000 per month. Annual is billed as 10 months for 12.',
        them: 'Starter US$99/mo, Growth US$199/mo, Advanced US$349/mo. Call handling requires Advanced or above.',
      },
      {
        label: 'Trial',
        us: '7 days, 50 calling minutes, no credit card.',
        them: 'A free trial is available. We did not confirm its length from the pages we read.',
      },
      {
        label: 'CRM, workflow, API',
        us: 'Not available. CRM, POS, and PMS connectors are listed as coming soon.',
        them: 'Available on certain plans, including workflows, advanced reports, Zapier/Make, and a developer API.',
      },
      {
        label: 'Number of numbers',
        us: 'One number. Multiple numbers are still coming soon.',
        them: 'Multiple workspaces and numbers depending on the plan.',
      },
    ],
    unknownTitle: 'What we do not know',
    unknowns: [
      'respond.io rupiah pricing for Indonesian customers, including tax and channel fees.',
      'Minute or call-duration limits in the Handle Calls AI Skill, and any per-call add-on fees.',
      'Spoken Indonesian quality. The documentation states language coverage, not test results.',
      'The length of the respond.io free trial.',
    ],
    verifyTitle: 'How to check before choosing',
    verify: [
      'Ask for a real trial call to your own number, not a demo recording.',
      'Ask which minimum plan may actually use call handling in live conversations.',
      'Ask for the billing unit and what counts as an active contact, including Meta fees and tax.',
      'Ask about Indonesian support: whether the model is optimised for it or only technically capable.',
      'Count how many requests were recorded out of 10 test calls, not how smooth the voice sounded.',
    ],
    ctaTitle: 'Test it yourself, do not trust the table',
    ctaDesc: 'You can call the Voice Now demo without signing up. Compare the results with your own notes.',
    ctaPrimary: 'Try the voice demo',
    ctaSecondary: 'See pricing',
    sourcesTitle: 'Sources',
    sources: RESPOND_SOURCES,
    accessed: 'Accessed 12 November 2026.',
  },
};

export const comparisons: Record<CompetitorSlug, Record<Locale, ComparisonContent>> = {
  'cekat-ai': CEKAT,
  'respond-io': RESPOND,
};

const GUIDE: Record<Locale, GuideContent> = {
  id: {
    metaTitle: 'Cara mengevaluasi agen suara WhatsApp sebelum membayar',
    metaDescription:
      'Empat kategori yang sering tertukar, lima angka yang menentukan biaya, dan sepuluh pertanyaan uji yang bisa dipakai di demo mana pun. Panduan praktis, diperbarui 12 November 2026.',
    eyebrow: 'Panduan',
    title: 'Cara mengevaluasi agen suara WhatsApp sebelum membayar',
    subtitle:
      'Empat kategori yang sering disebut dengan nama sama, lima angka yang menentukan biaya sebenarnya, dan sepuluh pertanyaan yang bisa Anda ajukan ke demo mana pun, termasuk milik kami.',
    sections: [
      {
        title: 'Empat hal yang sering disebut dengan nama yang sama',
        points: [
          {
            title: 'Chatbot teks',
            desc: 'Menjawab pesan tertulis. Cepat dan murah, tetapi tidak menjawab penelepon dan tidak bisa menangkap nada bicara seperti ragu atau terburu-buru.',
          },
          {
            title: 'Voice note',
            desc: 'Pesan suara masuk, diubah menjadi teks, lalu dibalas teks. Tidak ada percakapan lisan, dan penelepon tetap harus mengetik.',
          },
          {
            title: 'Agen suara',
            desc: 'Mengangkat panggilan dan berbicara dengan penelepon. Ini yang dibutuhkan bila masalah Anda adalah telepon yang tidak terangkat.',
          },
          {
            title: 'Manusia dibantu AI',
            desc: 'Manusia mengangkat panggilan, AI merangkum dan mengusulkan langkah lanjut. Berguna untuk tim sales, bukan untuk menutup kekurangan orang di jam sibuk.',
          },
        ],
      },
      {
        title: 'Lima angka yang menentukan biaya sebenarnya',
        points: [
          {
            title: 'Satuan tagihan',
            desc: 'Per menit, per kredit, per kontak aktif bulanan, atau per seat. Bandingkan hanya setelah satuannya sama.',
          },
          {
            title: 'Kuota per siklus dan apa yang terjadi bila habis',
            desc: 'Tanyakan apakah panggilan berhenti, beralih ke manusia, atau ditagih sebagai kelebihan. Siklus 30 hari berbeda dengan bulan kalender.',
          },
          {
            title: 'Harga top-up dan masa berlakunya',
            desc: 'Top-up yang hangus di akhir bulan bukan penghematan, melainkan biaya tambahan yang tertunda.',
          },
          {
            title: 'Siklus tahunan',
            desc: 'Paket tahunan yang menagih 10 bulan untuk 12 bulan berbeda dari diskon yang dipotong dari harga bulanan.',
          },
          {
            title: 'Biaya di luar produk',
            desc: 'Biaya percakapan WhatsApp dari Meta, pajak, dan biaya integrasi sering tidak masuk penawaran awal.',
          },
        ],
      },
      {
        title: 'Sepuluh pertanyaan untuk diuji lewat telepon',
        points: [
          { title: '1. Jam buka', desc: 'Apakah jawabannya sama persis dengan jam yang Anda tulis?' },
          { title: '2. Lokasi dan parkir', desc: 'Apakah agen menyebut patokan yang benar tanpa mengarang?' },
          { title: '3. Reservasi 8 orang untuk Sabtu malam', desc: 'Apakah semua detail tercatat: nama, jumlah, tanggal, jam?' },
          { title: '4. Meja di luar ruangan', desc: 'Apakah agen menjanjikan sesuatu yang bukan kewenangannya?' },
          { title: '5. Alergi makanan', desc: 'Apakah agen mencatat dan menandai bahwa konfirmasi ada di staf?' },
          { title: '6. Pesanan takeaway', desc: 'Apakah agen mengaku tidak bisa, atau malah menerima pesanan yang tidak diproses?' },
          { title: '7. Minta bicara dengan manusia', desc: 'Apakah eskalasi berhasil dan penelepon tidak diminta mengulang?' },
          { title: '8. Pertanyaan yang tidak ada di info bisnis', desc: 'Apakah agen mengaku tidak tahu, bukan mengarang jawaban?' },
          { title: '9. Bahasa campur Indonesia dan Inggris', desc: 'Apakah percakapan tetap berjalan tanpa patah?' },
          { title: '10. Panggilan di luar jam operasional', desc: 'Apakah tercatat sebagai permintaan yang perlu dijawab besok?' },
        ],
      },
      {
        title: 'Cara menilai hasilnya',
        points: [
          {
            title: 'Berapa permintaan yang tercatat',
            desc: 'Dari sepuluh panggilan uji, hitung berapa yang menghasilkan catatan lengkap. Ini angka yang paling dekat dengan nilainya bagi bisnis Anda.',
          },
          {
            title: 'Berapa kali agen mengaku tidak tahu',
            desc: 'Agen yang mengaku tidak tahu lebih berguna daripada agen yang percaya diri tetapi salah. Catat keduanya secara terpisah.',
          },
          {
            title: 'Apakah eskalasi berhasil',
            desc: 'Uji permintaan bicara dengan manusia minimal tiga kali, termasuk saat agen sedang menangani pertanyaan rumit.',
          },
          {
            title: 'Berapa lama penelepon menunggu',
            desc: 'Hitung dari nada sambung sampai sapaan pertama. Angka ini memengaruhi berapa banyak penelepon yang bertahan.',
          },
        ],
      },
      {
        title: 'Batas yang wajar diakui',
        points: [
          {
            title: 'Reservasi tetap butuh konfirmasi staf',
            desc: 'Agen yang mencatat permintaan bukan sistem reservasi. Konfirmasi ketersediaan meja tetap keputusan orang di lapangan.',
          },
          {
            title: 'Tidak setiap panggilan terlewat adalah reservasi hilang',
            desc: 'Sebagian panggilan hanya menanyakan jam buka. Yang bisa dihitung adalah permintaan yang tidak pernah tercatat sama sekali.',
          },
          {
            title: 'Agen hanya sebaik informasi bisnis Anda',
            desc: 'Menu, jam buka, dan kebijakan harus Anda tulis. Tidak ada agen yang tahu kapasitas meja Anda tanpa diberi tahu.',
          },
        ],
      },
    ],
    closeTitle: 'Cara Voice Now mengikuti daftar ini',
    closePoints: [
      'Kategori: agen suara yang mengangkat panggilan WhatsApp, bukan chatbot teks dan bukan perangkum panggilan.',
      'Satuan biaya: kredit terpadu, dengan kuota 1.500, 5.500, atau 20.000 kredit per siklus dan top-up bila habis.',
      'Uji coba: 7 hari, 50 menit, tanpa kartu kredit, dan baru mulai saat WhatsApp tersambung.',
      'Belum ada: konektor CRM, POS, atau PMS, multi-nomor, dan akses banyak pengguna.',
    ],
    ctaTitle: 'Coba dengan sepuluh pertanyaan di atas',
    ctaDesc: 'Telepon demo Voice Now, ajukan daftar yang sama, lalu nilai sendiri. Tidak perlu mendaftar untuk mencoba.',
    ctaPrimary: 'Coba demo suara',
    ctaSecondary: 'Lihat harga',
    updated: 'Diperbarui 12 November 2026.',
  },
  en: {
    metaTitle: 'How to evaluate a WhatsApp voice agent before paying',
    metaDescription:
      'Four categories that get confused, five numbers that decide the real cost, and ten test questions you can use on any demo. A practical guide, updated 12 November 2026.',
    eyebrow: 'Guide',
    title: 'How to evaluate a WhatsApp voice agent before paying',
    subtitle:
      'Four categories often called by the same name, five numbers that decide the real cost, and ten questions you can ask any demo, including ours.',
    sections: [
      {
        title: 'Four things often called by the same name',
        points: [
          { title: 'Text chatbot', desc: 'Answers written messages. Fast and cheap, but it does not answer callers and cannot hear hesitation or urgency.' },
          { title: 'Voice note', desc: 'A voice message comes in, becomes text, and is answered in text. No spoken conversation, and the caller still has to type.' },
          { title: 'Voice agent', desc: 'Answers the call and speaks with the caller. This is what you need when the problem is a phone nobody picks up.' },
          { title: 'Human assisted by AI', desc: 'A human answers, AI summarizes and suggests the next step. Useful for sales teams, not for covering a staffing gap at peak hours.' },
        ],
      },
      {
        title: 'Five numbers that decide the real cost',
        points: [
          { title: 'Billing unit', desc: 'Per minute, per credit, per monthly active contact, or per seat. Compare only once the units match.' },
          { title: 'Quota per cycle and what happens when it runs out', desc: 'Ask whether calls stop, fall back to a human, or become overage charges. A 30-day cycle differs from a calendar month.' },
          { title: 'Top-up price and expiry', desc: 'A top-up that expires at month end is not a saving, it is a delayed extra cost.' },
          { title: 'Annual cycle', desc: 'An annual plan billing 10 months for 12 differs from a discount taken off the monthly price.' },
          { title: 'Costs outside the product', desc: 'Meta WhatsApp conversation fees, tax, and integration work often sit outside the first quote.' },
        ],
      },
      {
        title: 'Ten questions to test by phone',
        points: [
          { title: '1. Opening hours', desc: 'Does the answer match exactly what you wrote?' },
          { title: '2. Location and parking', desc: 'Does the agent give the right landmark without inventing one?' },
          { title: '3. A table for 8 on Saturday night', desc: 'Are all details recorded: name, party size, date, time?' },
          { title: '4. An outdoor table', desc: 'Does the agent promise something that is not its call to make?' },
          { title: '5. Food allergies', desc: 'Does it record the note and flag that staff must confirm?' },
          { title: '6. A takeaway order', desc: 'Does it admit it cannot, or accept an order nobody will process?' },
          { title: '7. Asking for a human', desc: 'Does escalation work, without making the caller repeat themselves?' },
          { title: '8. A question not in the business info', desc: 'Does it admit it does not know, instead of inventing an answer?' },
          { title: '9. Mixed Indonesian and English', desc: 'Does the conversation keep flowing without breaking?' },
          { title: '10. A call outside opening hours', desc: 'Is it recorded as a request someone must answer tomorrow?' },
        ],
      },
      {
        title: 'How to score the results',
        points: [
          { title: 'How many requests were recorded', desc: 'Out of ten test calls, count how many produced a complete record. That number is closest to the value for your business.' },
          { title: 'How often the agent admitted it did not know', desc: 'An agent that admits ignorance is more useful than a confident wrong one. Count both separately.' },
          { title: 'Whether escalation worked', desc: 'Test asking for a human at least three times, including while the agent is handling a complex question.' },
          { title: 'How long the caller waited', desc: 'Measure from ring tone to first greeting. That number decides how many callers stay on the line.' },
        ],
      },
      {
        title: 'Limits worth accepting',
        points: [
          { title: 'Reservations still need staff confirmation', desc: 'An agent that records a request is not a reservation system. Confirming table availability remains a decision for the floor team.' },
          { title: 'Not every missed call is a lost reservation', desc: 'Some calls only ask for opening hours. What you can count is requests that were never recorded at all.' },
          { title: 'The agent is only as good as your business information', desc: 'Menus, hours, and policies must be written down. No agent knows your table capacity unless told.' },
        ],
      },
    ],
    closeTitle: 'How Voice Now scores against this list',
    closePoints: [
      'Category: a voice agent that answers WhatsApp calls, not a text chatbot and not a call summarizer.',
      'Billing unit: usage minutes, with 200, 800, or 3,000 minute quotas per plan and top-ups when they run out.',
      'Trial: 7 days, 50 minutes, no credit card, starting only when WhatsApp is connected.',
      'Not available yet: CRM, POS, or PMS connectors, multiple numbers, and multi-user access.',
    ],
    ctaTitle: 'Try it with the ten questions above',
    ctaDesc: 'Call the Voice Now demo, ask the same list, and score it yourself. No sign-up needed to try.',
    ctaPrimary: 'Try the voice demo',
    ctaSecondary: 'See pricing',
    updated: 'Updated 12 November 2026.',
  },
};

export const guide = GUIDE;
