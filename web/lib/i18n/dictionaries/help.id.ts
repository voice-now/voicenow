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
  docs: { title: string; terms: string; privacy: string };
  /** Diikuti SHA build singkat; baris disembunyikan bila build tidak membawa SHA. */
  version: string;
};

export const helpId: HelpDict = {
  title: 'Bantuan',
  subtitle: 'Jawaban dan dokumentasi.',
  status: {
    title: 'Status layanan',
    sub: 'WhatsApp dan agen.',
    wa: 'WhatsApp',
    agent: 'Agen',
    waHelp: {
      logged_in: 'Nomor WhatsApp bisnis Anda tertaut ke Voice Now.',
      qr_pending: 'Nomor sudah tertaut; aktivasi kanal dari Meta masih diproses. Periksa lagi beberapa saat.',
      offline: 'Agen tidak dapat menjawab pesan sampai WhatsApp bisnis tersambung.',
      unknown: 'Halaman ini mencoba memeriksa lagi secara otomatis.',
    },
    waLink: 'Buka Koneksi WhatsApp',
    agentState: {
      published: { label: 'Sudah diterbitkan', help: 'Perubahan di Agent Studio baru aktif setelah Anda menerbitkannya.' },
      draft: { label: 'Belum diterbitkan', help: 'Terbitkan agen di Agent Studio agar dapat menjawab pelanggan.' },
      suspended: { label: 'Ditangguhkan', help: 'Workspace ini ditangguhkan. Hubungi operator instalasi ini.' },
      expired: { label: 'Tidak aktif', help: 'Workspace ini tidak aktif. Hubungi operator instalasi ini atau tinjau batas pemakaian.' },
    },
    agentLink: 'Buka Agent Studio',
    readiness: 'WhatsApp terhubung belum tentu berarti agen siap. Kesiapan lengkap, termasuk batas pemakaian dari operator, tampil di Dashboard.',
    dashboardLink: 'Buka Dashboard',
  },
  faq: {
    title: 'Pertanyaan umum',
    sub: 'Jawaban singkat.',
    items: {
      // Sumber: src/prompts/templates.py:300-306 (PERMINTAAN & RESERVASI); src/tools.py:1033 (create_ticket);
      // docs/04-pipeline-spec.md:61-65; src/storage.py:701,721 (tiket open = menunggu konfirmasi staf).
      requests: {
        q: 'Apakah agen mengonfirmasi reservasi atau pesanan?',
        a: 'Tidak. Agen mencatat permintaan pelanggan, seperti reservasi, pesanan, atau janji temu, beserta detail yang ia sebutkan, lalu meneruskannya ke tim Anda. Agen tidak memeriksa ketersediaan dan tidak menjanjikan kepastian. Tim Anda yang meninjau dan mengonfirmasi permintaan di halaman Reservasi.',
        link: 'Buka Reservasi',
      },
      // Sumber: src/tools.py:1058 (escalate: staf menghubungi kembali, panggilan tidak diputus);
      // src/ticket.py:490-502 (tiket "minta dihubungi staf"); src/storage.py:724,755 (tampil di /reservations).
      staff: {
        q: 'Bisakah agen mengalihkan chat ke staf?',
        a: 'Bisa. Bila agen tidak dapat menjawab atau pelanggan meminta bicara dengan staf, percakapan pindah ke Human Inbox dengan alasan handoff. Tim Anda dapat mengambil alih dari Inbox dan mengembalikan percakapan ke AI saat sudah siap.',
        link: 'Buka Inbox',
      },
      // Sumber: web/lib/i18n/dictionaries/knowledge.id.ts:57,66,76,79,84; docs/02-architecture.md:55
      // (KB dirender dari konfigurasi terbit); web/app/(marketing)/terms/page.tsx:75-78.
      knowledge: {
        q: 'Dari mana agen mendapatkan jawabannya?',
        a: 'Dari informasi bisnis yang sudah Anda terbitkan di Agent Studio dan dari dokumen di Basis Pengetahuan. Dokumen dapat berupa file (PDF, DOCX, TXT, MD, atau HTML, maksimal 10 MB), tautan halaman, atau teks, dan dipakai agen setelah statusnya Siap. Isi tautan dibaca sekali saat ditambahkan, jadi tambahkan lagi bila halamannya berubah.',
        link: 'Buka Basis Pengetahuan',
      },
      // Sumber: web/lib/i18n/dictionaries/ops.id.ts:149 (testCall.desc), 163 (booking.open);
      // web/app/(app)/realtime/page.tsx:236-237 (permintaan uji tertaut ke /reservations).
      test: {
        q: 'Bagaimana cara mencoba agen?',
        a: 'Buka Uji agen lalu ketik pesan untuk mencoba keputusan dan pertanyaan alur. Halaman uji memeriksa keputusan alur saja; panggilan suara langsung belum diimplementasikan di build ini.',
        link: 'Buka Uji agen',
      },
      // Sumber: web/lib/i18n/dictionaries/account.id.ts:536,542 (qr.desc, qr.unlink);
      // web/app/(marketing)/support/page.tsx:133-135.
      disconnect: {
        q: 'Bagaimana cara memutus WhatsApp dari Voice Now?',
        a: 'Buka Dashboard lalu tekan Disconnect di kartu status WhatsApp (kontrol yang sama ada di halaman Integrasi, /integrations). Setelah itu agen berhenti menjawab pesan di nomor tersebut. Untuk menghubungkan lagi, ulangi pendaftaran resmi Meta di halaman Hubungkan WhatsApp.',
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
        link: 'Buka Kanal',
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
        a: 'Kami mengirim email ke alamat akun pemilik saat pelanggan minta dihubungi staf, saat WhatsApp bisnis terputus, dan saat batas pemakaian hampir tercapai atau sudah tercapai. Ketiganya aktif sejak awal dan dapat dimatikan satu per satu di Pengaturan, bagian Notifikasi email.',
        link: 'Buka Pengaturan',
      },
      // Batas pemakaian dijelaskan di docs; produk self-hosted ini tidak menjual
      // paket atau langganan.

      // Sumber: web/app/(marketing)/privacy/page.tsx:450,456-460 (Pasal 9); src/main.py:858 (WAV hanya debug);
      // src/metrics.py:126 (metrik tanpa audio/teks); web/app/(app)/calls/page.tsx:142 (ekspor CSV).
      recording: {
        q: 'Apakah percakapan direkam?',
        a: 'Tidak ada audio yang direkam atau disimpan. Voice note masuk ditranskripsi untuk giliran agen, dan transkripnya tidak disimpan di Inbox pada rilis ini. Panggilan suara langsung belum diimplementasikan di build ini. Pesan chat pelanggan disimpan di Inbox agar tim Anda dapat membaca dan menjawabnya.',
        link: 'Buka Inbox',
      },
      // Sumber: web/app/(marketing)/privacy/page.tsx:257 (Pasal 5), 293 (Pasal 6);
      // web/app/(marketing)/terms/page.tsx:183,288.
      deletion: {
        q: 'Bagaimana cara menghapus akun dan data saya?',
        a: 'Build ini tidak memiliki penghapusan otomatis. Pengaturan → Privasi & keamanan → Hapus akun hanya mencatat entri audit; operator harus menghapus data Postgres dan file secara manual mengikuti panduan privasi dan data. Catatan persetujuan dan audit tetap ada sampai operator menghapusnya.',
        link: 'Baca panduan privasi dan data',
      },
    },
  },
  // Sumber: web/app/(marketing)/terms/page.tsx; web/app/(marketing)/privacy/page.tsx.
  // Legal page tidak menyebut waktu tanggapan dukungan, jadi copy ini tidak menjanjikannya.
  contact: {
    title: 'Dokumentasi',
    sub: 'Panduan penyiapan dan referensi API.',
    support: 'Buka dokumentasi',
    privacy: 'Kebijakan Privasi',
    tip: '',
  },
  docs: {
    title: 'Legal',
    terms: 'Syarat & Ketentuan',
    privacy: 'Kebijakan Privasi',
  },
  version: 'Versi web',
};
