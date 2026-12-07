/**
 * Kamus help — ID adalah sumber copy; tipe di file ini dijaga parity-nya oleh help.en.ts.
 * FAQ hanya memuat perilaku produk yang terverifikasi di source; sumber (file:baris, per
 * 4 Nov 2026) tercatat di atas tiap jawaban. Jangan menambah FAQ tentang balasan AI chat /
 * Inbox AI (fitur belum rilis) atau hal yang tidak dapat dibuktikan dari source.
 */
export type HelpFaqId =
  | 'requests'
  | 'staff'
  | 'knowledge'
  | 'test'
  | 'disconnect'
  | 'whatsappModes'
  | 'whatsappHistory'
  | 'whatsappCalling'
  | 'whatsappSwitch'
  | 'whatsappLimits'
  | 'notifications'
  | 'trial'
  | 'plans'
  | 'quota'
  | 'cancel'
  | 'recording'
  | 'deletion';

export type HelpAgentState = 'published' | 'draft' | 'suspended' | 'expired';

export type HelpDict = {
  title: string;
  subtitle: string;
  status: {
    title: string;
    sub: string;
    wa: string;
    agent: string;
    /** Penjelasan per status useWaStatus; label badge memakai common.waStatus. */
    waHelp: Record<'logged_in' | 'qr_pending' | 'offline' | 'unknown', string>;
    waLink: string;
    agentState: Record<HelpAgentState, { label: string; help: string }>;
    agentLink: string;
    billingLink: string;
    /** docs/16: WhatsApp terhubung ≠ siap menerima panggilan. */
    readiness: string;
    dashboardLink: string;
  };
  faq: {
    title: string;
    sub: string;
    /** `link` = label tautan ke halaman terkait (href di halaman /help). */
    items: Record<HelpFaqId, { q: string; a: string; link: string }>;
  };
  contact: { title: string; sub: string; support: string; privacy: string; tip: string };
  docs: { title: string; terms: string; privacy: string; refund: string };
  /** Diikuti SHA build singkat; baris disembunyikan bila build tidak membawa SHA. */
  version: string;
};

export const helpId: HelpDict = {
  title: 'Bantuan',
  subtitle: 'Jawaban singkat dan cara menghubungi tim kami.',
  status: {
    title: 'Status layanan',
    sub: 'Ringkasan koneksi WhatsApp dan agen Anda saat ini.',
    wa: 'WhatsApp',
    agent: 'Agen',
    waHelp: {
      logged_in: 'Nomor WhatsApp bisnis Anda tertaut ke Voice Now.',
      qr_pending: 'Nomor sudah tertaut; aktivasi kanal dari Meta masih diproses. Periksa lagi beberapa saat atau hubungi dukungan.',
      offline: 'Agen tidak dapat menjawab panggilan sampai WhatsApp bisnis tersambung.',
      unknown: 'Halaman ini mencoba memeriksa lagi secara otomatis.',
    },
    waLink: 'Buka Koneksi WhatsApp',
    agentState: {
      published: { label: 'Sudah diterbitkan', help: 'Perubahan di Agen Saya baru aktif setelah Anda menerbitkannya.' },
      draft: { label: 'Belum diterbitkan', help: 'Terbitkan agen di Agen Saya agar dapat menjawab panggilan.' },
      suspended: { label: 'Layanan ditangguhkan', help: 'Hubungi tim kami lewat email di bagian Hubungi kami untuk langkah berikutnya.' },
      expired: { label: 'Layanan berakhir', help: 'Pilih paket di halaman Tagihan untuk mengaktifkan agen lagi.' },
    },
    agentLink: 'Buka Agen Saya',
    billingLink: 'Buka Tagihan',
    readiness: 'WhatsApp terhubung belum tentu berarti agen siap. Kesiapan lengkap, termasuk sisa kuota, tampil di Dashboard.',
    dashboardLink: 'Buka Dashboard',
  },
  faq: {
    title: 'Pertanyaan umum',
    sub: 'Jawaban singkat tentang cara kerja Voice Now saat ini.',
    items: {
      // Sumber: src/prompts/templates.py:300-306 (PERMINTAAN & RESERVASI); src/tools.py:1033 (create_ticket);
      // docs/04-pipeline-spec.md:61-65; src/storage.py:701,721 (tiket open = menunggu konfirmasi staf).
      requests: {
        q: 'Apakah agen mengonfirmasi reservasi atau pesanan?',
        a: 'Tidak. Agen mencatat permintaan penelepon, seperti reservasi, pesanan, atau janji temu, beserta detail yang ia sebutkan, lalu meneruskannya ke tim Anda. Agen tidak memeriksa ketersediaan dan tidak menjanjikan kepastian. Tim Anda yang meninjau dan mengonfirmasi permintaan di halaman Reservasi.',
        link: 'Buka Reservasi',
      },
      // Sumber: src/tools.py:1058 (escalate: staf menghubungi kembali, panggilan tidak diputus);
      // src/ticket.py:490-502 (tiket "minta dihubungi staf"); src/storage.py:724,755 (tampil di /reservations).
      staff: {
        q: 'Bisakah agen menyambungkan penelepon ke staf?',
        a: 'Tidak. Agen tidak mengalihkan panggilan yang sedang berlangsung. Bila penelepon ingin bicara dengan staf, agen mencatat permintaan agar ia dihubungi kembali, dan permintaan itu muncul di halaman Reservasi. Tim Anda yang menelepon balik penelepon tersebut.',
        link: 'Buka Reservasi',
      },
      // Sumber: web/lib/i18n/dictionaries/knowledge.id.ts:57,66,76,79,84; docs/02-architecture.md:55
      // (KB dirender dari konfigurasi terbit); web/app/(marketing)/terms/page.tsx:75-78.
      knowledge: {
        q: 'Dari mana agen mendapatkan jawabannya?',
        a: 'Dari informasi bisnis yang sudah Anda terbitkan di Agen Saya dan dari dokumen di Basis Pengetahuan. Dokumen dapat berupa file (PDF, DOCX, TXT, MD, atau HTML, maksimal 10 MB), tautan halaman, atau teks, dan dipakai agen setelah statusnya Siap. Isi tautan dibaca sekali saat ditambahkan, jadi tambahkan lagi bila halamannya berubah.',
        link: 'Buka Basis Pengetahuan',
      },
      // Sumber: web/lib/i18n/dictionaries/ops.id.ts:149 (testCall.desc), 163 (booking.open);
      // web/app/(app)/realtime/page.tsx:236-237 (permintaan uji tertaut ke /reservations).
      test: {
        q: 'Bagaimana cara mencoba agen?',
        a: 'Buka halaman Uji agen, ketuk lingkaran untuk mulai bicara langsung dari browser, lalu izinkan akses mikrofon. Permintaan yang dicatat agen selama uji dapat dibuka di halaman Reservasi.',
        link: 'Buka Uji agen',
      },
      // Sumber: web/lib/i18n/dictionaries/account.id.ts:536,542 (qr.desc, qr.unlink);
      // web/app/(marketing)/support/page.tsx:133-135.
      disconnect: {
        q: 'Bagaimana cara memutus WhatsApp dari Voice Now?',
        a: 'Buka halaman Integrasi di dashboard lalu pilih putuskan sambungan, atau minta tim membantu. Setelah itu agen berhenti menjawab panggilan di nomor tersebut. Untuk menghubungkan lagi, ulangi pendaftaran resmi Meta di halaman Hubungkan WhatsApp.',
        link: 'Buka Koneksi WhatsApp',
      },
      // Sumber: runs/META-COEXISTENCE-20261127/copy-pack.md §6 (copy final); perilaku mode
      // dirujuk docs/03-verified-api-reference.md#coexistence-whatsapp-business-app-27-november-2026.
      whatsappModes: {
        q: 'Apa bedanya dua cara menghubungkan WhatsApp?',
        a: 'Cara pertama memakai nomor khusus untuk komputer dan wajib menghapus akun WhatsApp Business di HP lebih dulu; nomor tidak bisa dibuka di HP. Cara kedua tetap memakai aplikasi WhatsApp di HP, tapi tidak bisa dipakai AI menelepon.',
        link: 'Baca panduan menghubungkan WhatsApp',
      },
      // Sumber: copy-pack.md §6; riwayat 6 bulan = 180 hari menurut dokumentasi Meta.
      whatsappHistory: {
        q: 'Kalau saya pilih coexistence, apakah chat lama hilang?',
        a: 'Tidak. Chat 6 bulan terakhir bisa ikut pindah kalau Anda setuju di jendela Meta.',
        link: 'Baca panduan menghubungkan WhatsApp',
      },
      // Sumber: copy-pack.md §6; Calling API tidak didukung pada mode coexistence (docs/03).
      whatsappCalling: {
        q: 'Kenapa panggilan AI tidak bisa di coexistence?',
        a: 'Panggilan AI butuh jalur khusus API. Kalau aplikasi WhatsApp tetap dipakai di nomor yang sama, jalur itu tidak tersedia.',
        link: 'Baca panduan menghubungkan WhatsApp',
      },
      // Sumber: copy-pack.md §6; langkah putuskan koneksi dari aplikasi WhatsApp Business.
      whatsappSwitch: {
        q: 'Bisakah saya pindah cara nanti?',
        a: 'Bisa. Putuskan dulu dari aplikasi WhatsApp (Pengaturan → Akun → Business Platform → Disconnect), lalu hubungkan ulang.',
        link: 'Buka Integrasi',
      },
      // Sumber: copy-pack.md §6; daftar fitur yang hilang dirinci di docs/kb/menghubungkan-whatsapp.md.
      whatsappLimits: {
        q: 'Apa yang tidak bisa dipakai di coexistence?',
        a: 'Grup, pesan sekali lihat, lokasi live, siaran, katalog/status, dan balasan cepat di aplikasi.',
        link: 'Baca panduan menghubungkan WhatsApp',
      },
      // Sumber: src/control_plane/notify.py:21,88 (tiga jenis, mati hanya bila dimatikan), 102,116,123,131;
      // src/control_plane/usage.py:410 (email hanya untuk tiket escalated);
      // web/app/(app)/settings/page.tsx:45,244 (saklar Notifikasi email).
      notifications: {
        q: 'Email pemberitahuan apa saja yang saya terima?',
        a: 'Kami mengirim email ke alamat akun pemilik saat penelepon minta dihubungi staf, saat WhatsApp bisnis terputus, dan saat kuota menit tersisa 20% atau habis. Ketiganya aktif sejak awal dan dapat dimatikan satu per satu di Pengaturan, bagian Notifikasi email.',
        link: 'Buka Pengaturan',
      },
      // Sumber: web/app/(marketing)/terms/page.tsx:162-186 (Pasal 3); docs/16-ui-ux-design-principles.md:105;
      // src/control_plane/quota.py:5 (kuota trial 50); src/control_plane/inbox_entitlement.py:4,18
      // (AI Inbox hanya Pro/Bisnis; trial tidak termasuk, consent ditolak 403 di src/unified_server_inbox_routes.py:144).
      trial: {
        q: 'Kapan trial dimulai dan apa yang terjadi setelahnya?',
        a: 'Trial 7 hari dimulai saat nomor WhatsApp bisnis Anda berhasil tersambung, dengan 300 kredit (hingga 15 menit telepon atau 300 balasan chat AI) serta AI Voice + AI Inbox, tanpa kartu kredit. Setelah 7 hari ada masa tenggang 3 hari; agen tetap menjawab dalam sisa kuota trial. Tidak ada tagihan otomatis: Anda sendiri yang memilih paket di halaman Tagihan. Bila sampai akhir masa tenggang belum ada paket yang dibayar, agen dihentikan dan data Anda disimpan 30 hari agar dapat dipulihkan bila Anda berlangganan dalam masa itu.',
        link: 'Buka Tagihan',
      },
      // Sumber: web/app/(marketing)/terms/page.tsx:92-159 (Pasal 2), 205-213 (DOKU, prabayar);
      // web/app/(app)/billing/page.tsx:114 (harga & kuota dari /api/billing/plans).
      plans: {
        q: 'Paket apa saja yang tersedia?',
        a: 'Tersedia paket Starter, Pro, dan Bisnis yang dapat dibayar bulanan atau tahunan, serta Enterprise dengan penawaran khusus. Kuota menit berlaku per siklus 30 hari, dan menit yang tidak terpakai tidak dibawa ke siklus berikutnya. Harga dan kuota tiap paket tampil di halaman Tagihan sebelum Anda membayar lewat DOKU.',
        link: 'Lihat paket di Tagihan',
      },
      // Sumber: web/app/(marketing)/terms/page.tsx:189-202 (Pasal 4); src/control_plane/payments.py:7;
      // src/control_plane/quota.py:63,258-294 (toleransi 10%); src/main.py:577 (sapaan lalu tutup);
      // deploy/tenant_gateway.py:38 (QUOTA_CUTOFF=1); web/app/(marketing)/support/page.tsx:197.
      quota: {
        q: 'Bagaimana jika menit habis sebelum siklus berakhir?',
        a: 'Tambah menit dengan membeli top-up atau memilih paket di halaman Tagihan. Kredit top-up berlaku 90 hari sejak pembelian dan tidak hangus saat kuota bulanan diperbarui. Bila kuota beserta toleransi 10% sudah terpakai, agen hanya menyapa lalu menutup panggilan sampai menit ditambah, paket baru aktif, atau siklus berikutnya dimulai.',
        link: 'Buka Tagihan',
      },
      // Sumber: web/app/(marketing)/support/page.tsx:138-140 (tanpa autodebit/perpanjangan otomatis);
      // web/app/(marketing)/terms/page.tsx:213,226-231,285;
      // web/app/(marketing)/refund/page.tsx:88,112-116,158-167,184.
      cancel: {
        q: 'Bagaimana cara berhenti berlangganan atau meminta pengembalian dana?',
        a: 'Tidak ada pendebetan atau perpanjangan otomatis: paket hanya berlanjut bila Anda membayar periode berikutnya, dan akses tetap aktif sampai akhir periode yang sudah dibayar. Untuk berhenti lebih awal, hubungi support@voicenow.id. Pengembalian dana diajukan lewat email yang sama paling lambat 30 hari sejak transaksi, dengan ID transaksi dari halaman Tagihan. Pembayaran ganda dikembalikan; pengembalian untuk sisa periode ditinjau satu per satu.',
        link: 'Baca Kebijakan Pengembalian Dana',
      },
      // Sumber: web/app/(marketing)/privacy/page.tsx:450,456-460 (Pasal 9); src/main.py:858 (WAV hanya debug);
      // src/metrics.py:126 (metrik tanpa audio/teks); web/app/(app)/calls/page.tsx:142 (ekspor CSV).
      recording: {
        q: 'Apakah panggilan direkam?',
        a: 'Tidak. Untuk panggilan pelanggan WhatsApp, Voice Now tidak merekam suara dan tidak menyimpan transkrip lengkap. Yang tersimpan adalah nomor atau nama penelepon, waktu, durasi, hasil panggilan, dan detail permintaan yang disebutkan penelepon. Riwayat panggilan dapat diekspor sebagai berkas CSV dari halaman Panggilan.',
        link: 'Buka Panggilan',
      },
      // Sumber: web/app/(marketing)/privacy/page.tsx:257 (Pasal 5), 293 (Pasal 6);
      // web/app/(marketing)/terms/page.tsx:183,288.
      deletion: {
        q: 'Bagaimana cara menghapus akun dan data saya?',
        a: 'Ajukan dari Pengaturan → Akun → Minta penghapusan akun (atau email privacy@voicenow.id). Penghapusan selesai paling lambat 30 hari setelah permintaan diterima. Catatan tagihan dan bukti persetujuan tetap disimpan sesuai kewajiban hukum.',
        link: 'Baca Kebijakan Privasi',
      },
    },
  },
  // Sumber: web/app/(marketing)/terms/page.tsx:53; web/app/(marketing)/privacy/page.tsx:257;
  // web/app/(marketing)/refund/page.tsx:158-168; web/app/(marketing)/support/page.tsx:172-174.
  // Legal page tidak menyebut waktu tanggapan dukungan, jadi copy ini tidak menjanjikannya.
  contact: {
    title: 'Hubungi kami',
    sub: 'Kirim email ke alamat yang sesuai dengan kebutuhan Anda.',
    support: 'Layanan, tagihan, dan pengembalian dana',
    privacy: 'Privasi, salinan data, dan penghapusan akun',
    tip: 'Sebutkan email akun dan nama bisnis Anda di dalam pesan.',
  },
  docs: {
    title: 'Ketentuan & kebijakan',
    terms: 'Syarat & Ketentuan',
    privacy: 'Kebijakan Privasi',
    refund: 'Kebijakan Pengembalian Dana',
  },
  version: 'Versi web',
};
